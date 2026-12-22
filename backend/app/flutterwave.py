"""Flutterwave v3 collections requests."""
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit

import httpx

from .paystack import ProviderError

BASE = "https://api.flutterwave.com/v3"


class FlutterwaveRejected(ProviderError):
    """The provider expressly rejected the request."""


class Flutterwave:
    def __init__(self, client, key, mode="test"):
        self.client = client
        self.key = key.get_secret_value() if key else ""
        self.mode = mode
        prefix = "FLWSECK_TEST-" if mode == "test" else "FLWSECK-"
        if not self.key.startswith(prefix):
            raise ProviderError("Flutterwave credentials are not configured for this mode.")

    def request(self, method, path, **kwargs):
        try:
            response = self.client.request(method, BASE + path, headers={"Authorization": f"Bearer {self.key}"}, **kwargs)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            error_type = FlutterwaveRejected if status in {400, 401, 403, 422} else ProviderError
            raise error_type(f"Flutterwave returned HTTP {status}.") from None
        except (httpx.RequestError, ValueError):
            raise ProviderError("Flutterwave could not be reached or returned an unreadable response.") from None
        if not isinstance(body, dict) or body.get("status") != "success" or not isinstance(body.get("data"), dict):
            raise ProviderError("Flutterwave did not confirm the request.")
        return body["data"]

    def provision(self, *, reference, email, first_name, last_name, phone, identity_type, identity_number):
        payload = {
            "email": email, "firstname": first_name, "lastname": last_name,
            "currency": "NGN", "amount": 0, "is_permanent": True, "tx_ref": reference,
            "narration": "PaySplit salary collection", identity_type: identity_number,
        }
        if phone:
            payload["phonenumber"] = phone
        return self.request("POST", "/virtual-account-numbers", json=payload)

    def lookup_account(self, reference):
        return self.request("GET", "/virtual-account-numbers/" + quote(reference, safe=""))

    @staticmethod
    def account_details(details):
        number = details.get("account_number")
        bank = details.get("bank_name")
        name = details.get("account_name")
        if (not isinstance(number, str) or not re.fullmatch(r"[0-9]{10}", number)
                or not isinstance(bank, str) or not 0 < len(bank.strip()) <= 120):
            raise ProviderError("Flutterwave did not return complete virtual account details.")
        # An empty string represents an omitted provider name in the existing non-null column.
        account_name = name.strip() if isinstance(name, str) and len(name.strip()) <= 160 else ""
        return dict(account_number=number, bank_name=bank.strip(), account_name=account_name)

    def checkout(self, payment, email, origin):
        whole, fraction = divmod(payment.amount_kobo, 100)
        data = self.request("POST", "/payments", json={
            "tx_ref": payment.reference, "amount": f"{whole}.{fraction:02d}", "currency": payment.currency,
            "payment_options": "banktransfer", "redirect_url": origin + "/payments/flutterwave/return",
            "customer": {"email": email},
        })
        link = data.get("link")
        if not isinstance(link, str) or len(link) > 500:
            raise ProviderError("Flutterwave did not return a checkout link.")
        parsed = urlsplit(link)
        hosts = {"checkout.flutterwave.com"}
        if self.mode == "test":
            hosts.add("checkout-v2.dev-flutterwave.com")
        if parsed.scheme != "https" or parsed.netloc not in hosts:
            host = parsed.hostname or ""
            detail = host if re.fullmatch(r"[a-z0-9.-]{1,100}", host) else "unknown host"
            raise ProviderError(f"Flutterwave returned an unexpected checkout destination ({detail}).")
        return link

    def verify(self, transaction_id):
        return self.request("GET", f"/transactions/{transaction_id}/verify")


def confirmation_issue(payment, data, transaction_id):
    if data.get("status") != "successful":
        return "Flutterwave has not confirmed successful payment."
    try:
        amount_matches = Decimal(str(data.get("amount"))) == Decimal(payment.amount_kobo) / 100
    except InvalidOperation:
        amount_matches = False
    if (str(data.get("id")) != str(transaction_id) or data.get("tx_ref") != payment.reference
            or data.get("currency") != payment.currency or not amount_matches):
        return "Verified payment reference, amount, or currency does not match the pending payment."
    if data.get("payment_type") != "bank_transfer":
        return "Flutterwave did not confirm a bank transfer for this payment."
    meta = data.get("meta")
    account = meta.get("virtualaccountnumber") if isinstance(meta, dict) else None
    if not account:
        return "Flutterwave did not confirm the destination virtual account. No salary credit was posted."
    if account != payment.account_number:
        return "Flutterwave confirmed a different virtual account. No salary credit was posted."
    return None
