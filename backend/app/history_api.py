from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, and_, case, cast, func, literal, or_, select, union_all
from sqlalchemy.orm import aliased

from .api import Database, User
from .ledger import ExecutionError, account_balance, send_test_payout
from .ledger_models import BeneficiaryPayout, LedgerAccount, LedgerMovement, SalaryCredit, SplitOutcome, SplitRun, TestBeneficiarySettlement
from .models import MAX_TARGET_KOBO, Beneficiary, Wallet
from .provider_models import FlutterwavePayment

router = APIRouter(prefix="/api/v1", tags=["ledger history"])


class HistoryEntry(BaseModel):
    id: UUID
    name: str
    date: datetime
    amount_kobo: int
    destination_type: Literal["salary", "wallet", "beneficiary"]
    status: Literal["posted", "awaiting_payout_integration", "skipped", "payout_queued", "payout_pending",
                    "payout_succeeded", "payout_failed", "payout_reversed"]
    reference: str | None = None
    note: str | None = None
    simulated: bool = False
    destination_id: UUID | None = None
    wallet_direction: Literal["in", "out"] | None = None
    rule_id: UUID | None = None
    pay_cycle: date | None = None
    reversal_of_id: UUID | None = None
    source_name: str | None = None
    destination_name: str | None = None
    rule_name: str | None = None
    provider_reference: str | None = None


class SendMoneyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    amount_kobo: int = Field(strict=True, ge=1, le=MAX_TARGET_KOBO)


@router.post("/beneficiaries/{beneficiary_id}/transfers")
def send_money(beneficiary_id: UUID, payload: SendMoneyRequest, request: Request, user: User, session: Database):
    if not request.app.state.settings.uses_flutterwave_test_mode:
        raise HTTPException(503, "Send Money is unavailable.")
    try:
        movement = send_test_payout(session, user.id, beneficiary_id, payload.amount_kobo, payload.request_id)
        result = {"transaction_id": movement.id}
        session.commit()
        return result
    except ExecutionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/salary-balance")
def salary_balance(user: User, session: Database):
    account = session.scalar(select(LedgerAccount.id).where(
        LedgerAccount.owner_id == user.id, LedgerAccount.kind == "salary",
    ))
    return {"currency": "NGN", "balance_kobo": account_balance(session, account) if account else 0}


@router.get("/transaction-history", response_model=list[HistoryEntry])
def transaction_history(user: User, session: Database):
    debit = aliased(LedgerAccount)
    credit = aliased(LedgerAccount)
    split_credit = aliased(SalaryCredit)
    source_credit = aliased(SalaryCredit)
    source_outcome = aliased(SplitOutcome)
    test_reversal = aliased(LedgerMovement)
    source_wallet = aliased(Wallet)
    destination_wallet = aliased(Wallet)
    destination_beneficiary = aliased(Beneficiary)
    payment = aliased(FlutterwavePayment)
    source_movement_id = func.coalesce(LedgerMovement.reversal_of_id, LedgerMovement.id)
    source_reference = func.coalesce(source_credit.reference, split_credit.reference)
    collection_name = case(
        (source_reference.startswith("flutterwave"), "Flutterwave collection"),
        else_="Salary collection",
    )
    test_payout = aliased(TestBeneficiarySettlement)
    beneficiary_name = func.coalesce(test_payout.beneficiary_name, source_outcome.destination_name,
                                     source_outcome.rule_name, destination_beneficiary.name)
    payout_status = func.coalesce(BeneficiaryPayout.status, test_payout.status)
    payout_posting = and_(LedgerMovement.reversal_of_id.is_(None), payout_status.is_not(None))
    payout_id = func.coalesce(BeneficiaryPayout.outcome_id, source_outcome.id, test_payout.movement_id)
    postings = (
        select(
            case((LedgerMovement.reversal_of_id.is_(None),
                  func.coalesce(test_payout.legacy_outcome_id, LedgerMovement.id)),
                 else_=LedgerMovement.id).label("id"),
            case(
                (SplitOutcome.rule_name.is_not(None), SplitOutcome.rule_name),
                (LedgerMovement.kind == "reversal", "Ledger reversal"),
                (test_payout.legacy_outcome_id.is_not(None), source_outcome.rule_name),
                (test_payout.movement_id.is_not(None), test_payout.beneficiary_name),
                else_="Salary credit",
            ).label("name"),
            LedgerMovement.posted_at.label("date"), LedgerMovement.amount_kobo,
            case(
                (LedgerMovement.kind == "wallet_allocation", "wallet"),
                (LedgerMovement.kind == "payout_reserve", "beneficiary"),
                (debit.kind == "wallet", "wallet"),
                (debit.kind == "payout", "beneficiary"),
                else_="salary",
            ).label("destination_type"),
            case((and_(payout_posting, test_reversal.id.is_not(None)), "payout_reversed"),
                 (payout_posting, literal("payout_") + payout_status),
                 else_="posted").label("status"),
            case((payout_posting, literal("paysplit-payout-") + cast(payout_id, String)),
                 else_=SalaryCredit.reference).label("reference"),
            literal(None, String).label("note"),
            func.coalesce(or_(test_payout.movement_id.is_not(None), source_reference.startswith("admin:"),
                              source_reference.startswith("demo:"), source_reference.startswith("assessment:")), False)
            .label("simulated"),
            func.coalesce(credit.wallet_id, debit.wallet_id, source_outcome.destination_id, test_payout.beneficiary_id).label("destination_id"),
            case((debit.wallet_id.is_not(None), "out"), (credit.wallet_id.is_not(None), "in")).label("wallet_direction"),
            source_outcome.rule_id,
            func.coalesce(source_credit.pay_cycle, split_credit.pay_cycle).label("pay_cycle"),
            case((LedgerMovement.reversal_of_id.is_not(None),
                  func.coalesce(test_payout.legacy_outcome_id, LedgerMovement.reversal_of_id)))
            .label("reversal_of_id"),
            case((debit.kind == "wallet", func.coalesce(source_outcome.destination_name, source_outcome.rule_name, source_wallet.name)),
                 (debit.kind == "salary", "Salary balance"),
                 (debit.kind == "clearing", collection_name),
                 else_=beneficiary_name).label("source_name"),
            case((credit.kind == "wallet", func.coalesce(SplitOutcome.destination_name, SplitOutcome.rule_name, destination_wallet.name)),
                 (credit.kind == "salary", "Salary balance"),
                 (credit.kind == "payout", beneficiary_name),
                 else_=collection_name).label("destination_name"),
            source_outcome.rule_name.label("rule_name"),
            case((debit.kind == "payout", cast(BeneficiaryPayout.provider_id, String)),
                 (credit.kind == "payout", cast(BeneficiaryPayout.provider_id, String)),
                 else_=cast(payment.provider_transaction_id, String)).label("provider_reference"),
        )
        .join(debit, debit.id == LedgerMovement.debit_account_id)
        .join(credit, credit.id == LedgerMovement.credit_account_id)
        .outerjoin(source_wallet, source_wallet.id == debit.wallet_id)
        .outerjoin(destination_wallet, destination_wallet.id == credit.wallet_id)
        .outerjoin(SalaryCredit, SalaryCredit.movement_id == LedgerMovement.id)
        .outerjoin(source_credit, source_credit.movement_id == source_movement_id)
        .outerjoin(SplitOutcome, SplitOutcome.movement_id == LedgerMovement.id)
        .outerjoin(test_payout, test_payout.movement_id == source_movement_id)
        .outerjoin(test_reversal, test_reversal.reversal_of_id == test_payout.movement_id)
        .outerjoin(source_outcome, or_(source_outcome.movement_id == source_movement_id,
                                      source_outcome.id == test_payout.legacy_outcome_id))
        .outerjoin(destination_beneficiary, destination_beneficiary.id == func.coalesce(SplitOutcome.destination_id, source_outcome.destination_id))
        .outerjoin(SplitRun, SplitRun.id == source_outcome.run_id)
        .outerjoin(split_credit, split_credit.id == SplitRun.salary_credit_id)
        .outerjoin(payment, payment.credit_id == func.coalesce(source_credit.id, split_credit.id))
        .outerjoin(BeneficiaryPayout, BeneficiaryPayout.outcome_id == source_outcome.id)
        .where(LedgerMovement.owner_id == user.id)
    )
    outcomes = (
        select(
            SplitOutcome.id, SplitOutcome.rule_name, SplitRun.created_at, SplitOutcome.allocated_kobo,
            SplitOutcome.destination_type,
            case((SplitOutcome.status == "beneficiary_simulated", "awaiting_payout_integration"), else_="skipped"),
            literal(None, String), SplitOutcome.skip_reason,
            or_(SalaryCredit.reference.startswith("admin:"), SalaryCredit.reference.startswith("demo:"), SalaryCredit.reference.startswith("assessment:")),
            SplitOutcome.destination_id, literal(None, String),
            SplitOutcome.rule_id, SalaryCredit.pay_cycle, literal(None),
            literal("Salary balance"), func.coalesce(SplitOutcome.destination_name, SplitOutcome.rule_name),
            SplitOutcome.rule_name, cast(payment.provider_transaction_id, String),
        )
        .join(SplitRun, SplitRun.id == SplitOutcome.run_id)
        .join(SalaryCredit, SalaryCredit.id == SplitRun.salary_credit_id)
        .outerjoin(payment, payment.credit_id == SalaryCredit.id)
        .where(SplitOutcome.owner_id == user.id, SplitOutcome.movement_id.is_(None),
               ~select(TestBeneficiarySettlement.movement_id)
               .where(TestBeneficiarySettlement.legacy_outcome_id == SplitOutcome.id).exists())
    )
    history = union_all(postings, outcomes).subquery()
    rows = session.execute(select(history).order_by(history.c.date.desc(), history.c.id.desc())).mappings()
    return [HistoryEntry.model_validate(row) for row in rows]
