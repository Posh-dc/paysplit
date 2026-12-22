import re
from urllib.parse import quote
from uuid import UUID

import httpx

from .config import Settings
from .paystack import ProviderError

BASE_URL = "https://sandbox.monnify.com"
RESERVED = "/api/v2/bank-transfer/reserved-accounts"
MONIEPOINT_BANK_CODE = "50515"


class Monnify:
    def __init__(self, client: httpx.Client, settings: Settings):
        self.client = client
        self.settings = settings

    def request(self, method: str, path: str, step: str, *, missing=False, **kwargs) -> dict | None:
        try:
            response = self.client.request(method, BASE_URL + path, **kwargs)
            if missing and response.status_code == 404:
                return None
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            if step == "account creation":
                raise self.creation_error(exc.response, kwargs["json"]) from None
            raise ProviderError(f"Monnify sandbox {step} returned HTTP {exc.response.status_code}.") from None
        except (httpx.RequestError, ValueError):
            raise ProviderError(f"Monnify sandbox {step} could not be completed.") from None
        if (not isinstance(payload, dict) or payload.get("requestSuccessful") is not True
                or not isinstance(payload.get("responseBody"), dict)):
            if step == "account creation":
                raise self.creation_error(response, kwargs["json"])
            raise ProviderError(f"Monnify sandbox did not confirm {step}.")
        return payload["responseBody"]

    def creation_error(self, response: httpx.Response, submitted: dict) -> ProviderError:
        summary = f"Monnify sandbox account creation returned HTTP {response.status_code}."
        try:
            payload = response.json()
        except ValueError:
            return ProviderError(summary)
        if not isinstance(payload, dict):
            return ProviderError(summary)
        code = str(payload.get("responseCode", ""))
        if re.fullmatch(r"[0-9]{1,6}", code):
            summary += f" Provider code {code}."
        message = payload.get("responseMessage")
        if isinstance(message, str):
            private_values = [*submitted.values(), self.settings.monnify_secret_key.get_secret_value(),
                              self.settings.monnify_api_key.get_secret_value()]
            for value in private_values:
                if isinstance(value, str) and value:
                    message = re.sub(re.escape(value), "redacted", message, flags=re.IGNORECASE)
            if re.fullmatch(r"[A-Za-z ,.'()/-]{1,180}", message.strip()):
                summary += " " + message.strip()
        return ProviderError(summary)

    def provision(self, *, owner: UUID, email: str, name: str) -> dict:
        settings = self.settings
        identity_field = "bvn" if settings.monnify_sandbox_bvn else "nin"
        identity = settings.monnify_sandbox_bvn or settings.monnify_sandbox_nin
        login = self.request("POST", "/api/v1/auth/login", "authentication", auth=(
            settings.monnify_api_key.get_secret_value(), settings.monnify_secret_key.get_secret_value(),
        ))
        token = login.get("accessToken")
        if not isinstance(token, str) or not token or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
            raise ProviderError("Monnify sandbox did not return a usable access token.")
        headers = {"Authorization": f"Bearer {token}"}
        contract = settings.monnify_contract_code.get_secret_value()
        reference = f"paysplit-salary-{owner}"
        resource = RESERVED + "/" + quote(reference, safe="")
        details = self.request("GET", resource, "account lookup", headers=headers, missing=True)
        if details is None:
            identity_payload = {identity_field: identity.get_secret_value()} if identity else {}
            try:
                self.request("POST", RESERVED, "account creation", headers=headers, json={
                    "accountReference": reference, "accountName": name,
                    "currencyCode": "NGN", "contractCode": contract, "customerEmail": email,
                    "customerName": name, "getAllAvailableBanks": False,
                    "preferredBanks": [MONIEPOINT_BANK_CODE],
                    **identity_payload,
                })
            except ProviderError as exc:
                # A timeout or duplicate response may follow creation on the provider side.
                try:
                    details = self.request("GET", resource, "account recovery", headers=headers, missing=True)
                except ProviderError:
                    raise exc from None
                if details is None:
                    raise exc from None
            if details is None:
                details = self.request("GET", resource, "account confirmation", headers=headers)

        customer_email = details.get("customerEmail")
        accounts = details.get("accounts")
        if (details.get("accountReference") != reference or details.get("contractCode") != contract
                or details.get("status") != "ACTIVE" or details.get("currencyCode") != "NGN"
                or not isinstance(customer_email, str) or customer_email.casefold() != email.casefold()
                or not isinstance(accounts, list)):
            raise ProviderError("Monnify sandbox did not confirm a matching active reserved account.")
        for account in accounts:
            if not isinstance(account, dict):
                continue
            number = account.get("accountNumber")
            bank = account.get("bankName")
            name = account.get("accountName") or details.get("accountName")
            if (isinstance(number, str) and re.fullmatch(r"[0-9]{10}", number)
                    and isinstance(bank, str) and 0 < len(bank.strip()) <= 120
                    and isinstance(name, str) and 0 < len(name.strip()) <= 160):
                return {"reference": reference, "account_number": number,
                        "bank_name": bank.strip(), "account_name": name.strip()}
        raise ProviderError("Monnify sandbox did not return complete reserved account details.")
