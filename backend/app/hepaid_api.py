import hashlib
import hmac
import json
import re
from datetime import datetime
from time import time
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from .api import Database
from .hepaid import HePaid, provider_uuid
from .ledger import ExecutionError, record_confirmed_salary
from .ledger_models import BeneficiaryPayout
from .paystack import ProviderError, as_object
from .payouts import reconcile_payout, reconcile_run
from .provider_models import HePaidSalaryAccount

router = APIRouter(prefix="/api/v1", tags=["HePaid sandbox"])


async def signed_hepaid_event(request: Request) -> dict:
    secret = request.app.state.settings.hepaid_webhook_secret
    if not secret:
        raise HTTPException(503, "HePaid webhooks are not configured.")
    signature = request.headers.get("hepaid-signature", "")
    match = re.fullmatch(r"t=([0-9]{1,12}),\s*v1=([0-9a-f]{64})", signature)
    if not match or abs(time() - int(match[1])) > 300:
        raise HTTPException(401, "Invalid HePaid signature or timestamp.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1024 * 1024:
            raise HTTPException(413, "HePaid webhook is too large.")
        raw.extend(chunk)
    expected = hmac.new(secret.get_secret_value().encode(), match[1].encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, match[2]):
        raise HTTPException(401, "Invalid HePaid signature.")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid HePaid event body.") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "Invalid HePaid event body.")
    return data


def confirmed_credit(data):
    reference = data.get("reference")
    amount, paid, fee = (data.get(k) for k in ("amount", "amountPaid", "fee"))
    if (
        data.get("mode") != "Test" or data.get("status") != "Succeeded" or data.get("currency") != "NGN"
        or data.get("source") != "VirtualAccount" or not isinstance(reference, str)
        or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,113}", reference)
        or any(type(n) is not int for n in (amount, paid, fee)) or not 0 <= fee < paid
        or not 0 < amount <= paid or data.get("amountRefunded") != 0
    ):
        raise ValueError("HePaid did not confirm a successful Nigerian test collection credit.")
    paid_at = datetime.fromisoformat(data["paidAt"])
    if paid_at.utcoffset() is None:
        raise ValueError("HePaid did not confirm the payment time.")
    return (
        reference, provider_uuid(data.get("id")), provider_uuid(data.get("virtualAccountId")),
        provider_uuid(data.get("productId")), amount, paid, fee, paid_at,
    )


@router.post("/webhooks/hepaid")
def webhook(event: Annotated[dict, Depends(signed_hepaid_event)], request: Request, session: Database):
    if event.get("mode") != "Test":
        return {"status": "ignored"}
    settings = request.app.state.settings
    client = request.app.state.provider_client
    data = as_object(event.get("data"))
    event_type = event.get("type")
    if event_type in ("transfer.succeeded", "transfer.failed", "transfer.reversed"):
        ref = data.get("reference")
        if not isinstance(ref, str) or not ref.startswith("paysplit-payout-"):
            return {"status": "ignored"}
        try:
            outcome_id = UUID(ref.removeprefix("paysplit-payout-"))
        except ValueError:
            return {"status": "ignored"}
        payout = session.get(BeneficiaryPayout, outcome_id)
        if payout is None:
            return {"status": "ignored"}
        try:
            reconcile_payout(session, HePaid(client, settings), settings, payout.owner_id, outcome_id, submit=False)
            session.commit()
        except ProviderError as exc:
            raise HTTPException(503, str(exc)) from None
        return {"status": "received"}
    if event_type != "virtual_account.credited":
        return {"status": "ignored"}

    try:
        notification = confirmed_credit(as_object(data.get("transaction")))
        ref, transaction_id, account_id, product_id, _, paid, fee, paid_at = notification
        if provider_uuid(as_object(data.get("virtualAccount")).get("id")) != account_id:
            raise ValueError("The HePaid event does not match the credited account.")
    except (ValueError, KeyError, TypeError, ProviderError):
        raise HTTPException(422, "Invalid HePaid collection credit event.") from None
    account = session.scalar(select(HePaidSalaryAccount).where(
        HePaidSalaryAccount.provider_id == account_id, HePaidSalaryAccount.product_id == product_id,
    ))
    if account is None:
        return {"status": "ignored"}
    try:
        verified = HePaid(client, settings).request("POST", f"transactions/{quote(ref, safe='')}/verify", key=uuid4().hex)
        if confirmed_credit(verified) != notification:
            raise ValueError("HePaid verification did not match this collection credit.")
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "HePaid verification did not match this collection credit.") from None
    cycle = paid_at.astimezone(ZoneInfo("Africa/Lagos")).date().replace(day=1)
    try:
        credit, run, _ = record_confirmed_salary(session, account.owner_id, f"hepaid:{transaction_id}", cycle, paid - fee)
        session.commit()
    except ExecutionError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    if run:
        reconcile_run(session, client, settings, account.owner_id, run.id)
    return {"status": "recorded", "credit_id": credit.id, "run_id": run.id if run else None}
