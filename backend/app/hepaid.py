import json
import re
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken

from .config import Settings
from .paystack import ProviderError

BASE_URL = "https://hepaid-be-dev-14573850302.europe-west1.run.app/v1"


def recipient_cipher(settings: Settings) -> Fernet:
    key = settings.hepaid_recipient_encryption_key
    if not key:
        raise ProviderError("HePaid recipient encryption is not configured.")
    try:
        return Fernet(key.get_secret_value().encode())
    except ValueError:
        raise ProviderError("HePaid recipient encryption is not configured correctly.") from None


def seal_destination(settings: Settings, account: str, bank_code: str, account_name: str) -> bytes:
    return recipient_cipher(settings).encrypt(json.dumps({
        "accountNumber": account, "bankCode": bank_code, "accountName": account_name,
    }).encode())


def open_destination(settings: Settings, value: bytes) -> dict:
    try:
        return json.loads(recipient_cipher(settings).decrypt(value))
    except (InvalidToken, ValueError):
        raise ProviderError("The HePaid payout destination could not be decrypted.") from None


class HePaid:
    def __init__(self, client: httpx.Client, settings: Settings):
        if not settings.hepaid_secret_key:
            raise ProviderError("HePaid sandbox access is not configured.")
        self.client = client
        self.key = settings.hepaid_secret_key.get_secret_value()

    def request(self, method: str, path: str, *, body=None, key=None, missing=False) -> dict | None:
        headers = {"Authorization": f"Bearer {self.key}"}
        if key:
            headers["Idempotency-Key"] = key
        try:
            response = self.client.request(method, f"{BASE_URL}/{path}", headers=headers, json=body)
            if missing and response.status_code == 404:
                return None
            response.raise_for_status()
            envelope = response.json()
        except (httpx.HTTPError, ValueError):
            raise ProviderError("HePaid could not complete the sandbox request.") from None
        if not isinstance(envelope, dict) or envelope.get("success") is not True or not isinstance(envelope.get("data"), dict):
            raise ProviderError("HePaid returned an unexpected sandbox response.")
        return envelope["data"]

    def product(self) -> UUID:
        info = self.request("GET", "product")
        if info.get("mode") != "Test" or info.get("keyKind") != "Secret":
            raise ProviderError("HePaid did not confirm an authenticated test product.")
        return provider_uuid(info.get("productId"))

    def provision(self, *, owner: UUID, email: str, name: str, bvn: str) -> dict:
        product = self.product()
        reference = f"paysplit-salary-{owner}"
        account = self.request("GET", f"virtual-accounts/{reference}", missing=True)
        if account is None:
            account = self.request("POST", "virtual-accounts", key=reference, body={
                "reference": reference, "customer": {"email": email, "name": name, "externalId": str(owner)},
                "accountName": name, "currency": "NGN", "identity": {"type": "Bvn", "number": bvn},
            })
        customer = account.get("customer")
        numbers = account.get("accounts")
        if (
            account.get("mode") != "Test" or account.get("currency") != "NGN" or account.get("status") != "Active"
            or account.get("reference") != reference or provider_uuid(account.get("productId")) != product
            or not isinstance(customer, dict) or customer.get("externalId") != str(owner)
            or not isinstance(numbers, list)
        ):
            raise ProviderError("HePaid has not confirmed an active collection account for this profile.")
        valid = [item for item in numbers if isinstance(item, dict)
                 and isinstance(item.get("accountNumber"), str) and re.fullmatch(r"[0-9]{10}", item["accountNumber"])
                 and isinstance(item.get("bankName"), str) and 0 < len(item["bankName"]) <= 120]
        name = account.get("accountName")
        if not valid or not isinstance(name, str) or not 0 < len(name) <= 160:
            raise ProviderError("HePaid did not return complete collection account details.")
        bank = next((item for item in valid if item.get("bankCode") == "035"), valid[0])
        return {"provider_id": provider_uuid(account.get("id")), "product_id": product, "reference": reference,
                "account_number": bank["accountNumber"], "bank_name": bank["bankName"], "account_name": name}

    def transfer(self, reference: str, amount: int, destination: dict) -> dict:
        return self.request("POST", "transfers", key=reference, body={
            "reference": reference, "amount": amount, "currency": "NGN", "recipient": destination,
            "narration": "PaySplit salary allocation",
        })


def provider_uuid(value) -> UUID:
    try:
        return UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise ProviderError("HePaid returned an invalid identifier.") from None
