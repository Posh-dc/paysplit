import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from .models import MAX_TARGET_KOBO

logger = logging.getLogger("uvicorn.error.paysplit.paystack")
DVA_UNAVAILABLE = "Dedicated virtual accounts are unavailable for this Paystack test integration."
REQUEST_FAILED = "Paystack could not complete the test request. Try again."


class ProviderError(Exception):
    pass


def as_object(value):
    return value if isinstance(value, dict) else {}


def _required_text(value, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or not value.isprintable():
        raise ProviderError("Paystack returned incomplete test account details.")
    return value


def _safe_provider_reason(step: str, status: int, result: dict) -> str:
    message = result.get("message")
    label = message.casefold() if isinstance(message, str) else ""
    if status == 403 and step in {"create_dedicated_account", "fetch_dedicated_account"}:
        if any(phrase in label for phrase in ("not available", "not enabled", "access denied")):
            return DVA_UNAVAILABLE
    if status == 401:
        return "Paystack rejected the test credentials."
    if status == 403:
        return "Paystack denied access to this operation."
    if status == 404 and "customer" in label and "not found" in label:
        return "Paystack customer not found."
    if status == 429:
        return "Paystack rate limit reached."
    if status >= 500:
        return "Paystack reported an upstream server error."
    return "Paystack rejected the request. Unrecognized provider message withheld."


@dataclass(frozen=True)
class Deposit:
    reference: str
    amount: int
    account_number: str
    customer_code: str

    @classmethod
    def from_payload(cls, data: dict):
        authorization = as_object(data.get("authorization"))
        account = authorization.get("receiver_bank_account_number")
        code = as_object(data.get("customer")).get("customer_code")
        reference = data.get("reference")
        amount = data.get("amount")
        if (
            authorization.get("channel") != "dedicated_nuban" or data.get("domain") != "test"
            or data.get("status") != "success" or data.get("currency") != "NGN"
            or not isinstance(reference, str) or not re.fullmatch(r"[A-Za-z0-9.=\-]{1,111}", reference)
            or type(amount) is not int or not 1 <= amount <= MAX_TARGET_KOBO
            or not isinstance(account, str) or not re.fullmatch(r"[0-9]{10}", account)
            or not isinstance(code, str) or not re.fullmatch(r"CUS_[A-Za-z0-9]{1,76}", code)
        ):
            raise ValueError("Invalid test dedicated-account deposit.")
        return cls(reference, amount, account, code)


def pay_cycle(data: dict) -> date:
    try:
        paid_at = datetime.fromisoformat(data["paid_at"])
        if paid_at.utcoffset() is None:
            raise ValueError
        return paid_at.astimezone(ZoneInfo("Africa/Lagos")).date().replace(day=1)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ProviderError("Paystack did not return a valid payment date.") from None


class Paystack:
    def __init__(self, client: httpx.Client, secret: str):
        self.client = client
        self.secret = secret

    def request(self, step, method, path, *, body=None, missing_ok=False):
        try:
            response = self.client.request(
                method, f"https://api.paystack.co{path}",
                headers={"Authorization": f"Bearer {self.secret}"},
                json=body,
            )
        except httpx.RequestError:
            logger.warning("Paystack step=%s upstream_status=none reason=transport_error", step)
            raise ProviderError(REQUEST_FAILED) from None
        status = response.status_code
        if step != "verify_transaction":
            logger.info("Paystack step=%s upstream_status=%d", step, status)
        if missing_ok and status == 404:
            return None
        try:
            result = as_object(response.json())
        except ValueError:
            result = {}
        if not response.is_success:
            reason = _safe_provider_reason(step, status, result)
            logger.warning("Paystack step=%s upstream_status=%d reason=%s", step, status, reason)
            raise ProviderError(DVA_UNAVAILABLE if reason == DVA_UNAVAILABLE else REQUEST_FAILED)
        if result.get("status") is not True or not isinstance(result.get("data"), dict):
            logger.warning("Paystack step=%s upstream_status=%d reason=unexpected_response", step, status)
            raise ProviderError("Paystack returned an unexpected test response.")
        return result["data"]

    def provision(self, email: str, first_name: str, last_name: str, phone: str) -> dict:
        contact = {"first_name": first_name, "last_name": last_name, "phone": phone}
        customer = self.request("fetch_customer", "GET", f"/customer/{quote(email, safe='')}", missing_ok=True)
        existing = customer is not None
        if customer is None:
            customer = self.request("create_customer", "POST", "/customer", body={"email": email, **contact})
        code = customer.get("customer_code")
        if (
            customer.get("domain") != "test" or str(customer.get("email", "")).casefold() != email.casefold()
            or not isinstance(code, str) or not re.fullmatch(r"CUS_[A-Za-z0-9]{1,76}", code)
        ):
            logger.warning("Paystack step=validate_customer reason=customer_binding_mismatch")
            raise ProviderError("Paystack did not confirm the test customer.")
        previous = as_object(customer.get("dedicated_account"))
        if type(previous.get("id")) is int and previous["id"] > 0:
            data = self.request("fetch_dedicated_account", "GET", f"/dedicated_account/{previous['id']}")
        else:
            if existing and any(not customer.get(field) for field in contact):
                self.request("update_customer", "PUT", f"/customer/{code}",
                             body={field: customer.get(field) or value for field, value in contact.items()})
            logger.info("Paystack step=create_dedicated_account preferred_bank=test-bank")
            data = self.request("create_dedicated_account", "POST", "/dedicated_account",
                                body={"customer": code, "preferred_bank": "test-bank"})
        bank = as_object(data.get("bank"))
        account = data.get("account_number")
        if (
            data.get("active") is not True or data.get("assigned") is not True
            or data.get("currency") != "NGN" or bank.get("slug") != "test-bank"
            or as_object(data.get("customer")).get("customer_code") != code
            or not isinstance(account, str) or not re.fullmatch(r"[0-9]{10}", account)
            or type(data.get("id")) is not int or not 0 < data["id"] < 10**30
        ):
            logger.warning("Paystack step=validate_dedicated_account reason=account_binding_mismatch")
            raise ProviderError("Paystack did not confirm an assigned Nigerian test account.")
        try:
            bank_name = _required_text(bank.get("name"), 120)
            account_name = _required_text(data.get("account_name"), 160)
        except ProviderError:
            logger.warning("Paystack step=validate_dedicated_account reason=incomplete_account_details")
            raise
        return {
            "provider_id": str(data["id"]), "customer_code": code, "account_number": account,
            "bank_name": bank_name, "account_name": account_name,
        }

    def verify(self, reference: str) -> dict:
        return self.request("verify_transaction", "GET", f"/transaction/verify/{quote(reference, safe='')}")
