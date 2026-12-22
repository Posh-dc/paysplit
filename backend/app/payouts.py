import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .hepaid import HePaid, open_destination, provider_uuid
from .ledger import _lock_profile, reverse_movement
from .ledger_models import BeneficiaryPayout, SplitOutcome
from .notifications import record_notification
from .paystack import ProviderError, as_object

logger = logging.getLogger("uvicorn.error.paysplit.hepaid")
STATUSES = {"Pending": "pending", "Processing": "pending", "Succeeded": "succeeded",
            "Failed": "failed", "Reversed": "reversed"}


def payout_reference(outcome_id: UUID) -> str:
    return f"paysplit-payout-{outcome_id}"


def reconcile_payout(
    session: Session, provider: HePaid, settings: Settings, owner: UUID, outcome_id: UUID, *, submit: bool,
) -> None:
    profile = _lock_profile(session, owner)
    payout = session.get(BeneficiaryPayout, outcome_id, populate_existing=True)
    if payout is None or payout.owner_id != owner or payout.status in {"failed", "reversed"}:
        return
    outcome = session.get_one(SplitOutcome, outcome_id)
    reference = payout_reference(outcome_id)
    details = provider.request("GET", f"transfers/{reference}", missing=True)
    destination = open_destination(settings, payout.destination)
    if details is None:
        if (not submit or not settings.hepaid_sandbox_payouts_enabled or not profile.financially_eligible
                or payout.provider_id is not None or payout.status != "queued"):
            return
        if provider.product() != payout.product_id:
            raise ProviderError("The HePaid payout belongs to a different test product.")
        details = provider.transfer(reference, outcome.allocated_kobo, destination)
    status = STATUSES.get(details.get("status"))
    identifier = provider_uuid(details.get("id"))
    recipient = as_object(details.get("recipient"))
    if (
        status is None or details.get("reference") != reference
        or details.get("mode") != "Test" or details.get("currency") != "NGN"
        or provider_uuid(details.get("productId")) != payout.product_id
        or type(details.get("amount")) is not int or details["amount"] != outcome.allocated_kobo
        or (payout.provider_id is not None and payout.provider_id != identifier)
        or any(recipient.get(field) != destination[field] for field in ("accountNumber", "bankCode"))
    ):
        raise ProviderError("HePaid did not confirm a matching payout.")
    if payout.status == "succeeded" and status not in {"succeeded", "reversed"}:
        return
    if status in {"failed", "reversed"}:
        reverse_movement(session, owner, outcome.movement_id, provider_release=True)
    if status == "failed":
        record_notification(session, owner, "payout_failed", outcome.movement_id, "Beneficiary payout failed",
                            f'The payout for "{outcome.rule_name}" failed. The reserved amount was returned to your salary balance.')
    payout.provider_id = identifier
    payout.status = status


def reconcile_run(session: Session, client, settings: Settings, owner: UUID, run: UUID) -> None:
    rows = session.scalars(select(BeneficiaryPayout.outcome_id).join(
        SplitOutcome, SplitOutcome.id == BeneficiaryPayout.outcome_id,
    ).where(BeneficiaryPayout.owner_id == owner, SplitOutcome.run_id == run)).all()
    for outcome_id in rows:
        try:
            reconcile_payout(session, HePaid(client, settings), settings, owner, outcome_id, submit=True)
            session.commit()
        except ProviderError:
            session.rollback()
            logger.warning("HePaid payout remains queued or pending after a reconciliation error")
