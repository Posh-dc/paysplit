from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from .api import Database, User
from .ledger import ExecutionError, execute_split, preview_split
from .ledger_models import BeneficiaryPayout, LedgerMovement, SalaryCredit, SplitOutcome, SplitRun, TestBeneficiarySettlement
from .payouts import payout_reference, reconcile_run
from .provider_models import FlutterwavePayment

router = APIRouter(prefix="/api/v1", tags=["salary and split runs"])


class SalaryRead(BaseModel):
    pay_cycle: date
    salary_kobo: int
    posted_at: datetime
    reversed: bool
    run_id: UUID | None
    simulated: bool = False
    split_error: str | None = None


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pay_cycle: date

    @field_validator("pay_cycle")
    @classmethod
    def validate_cycle(cls, value: date) -> date:
        if value.day != 1:
            raise ValueError("Use the first day of the pay-cycle month.")
        return value


class RunConfirmation(RunRequest):
    preview_id: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")] | None = None


class OutcomeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rule_id: UUID
    rule_name: str
    destination_type: Literal["wallet", "beneficiary"]
    destination_id: UUID
    priority: int
    requested_kobo: int
    available_kobo: int | None = None
    allocated_kobo: int
    status: Literal["wallet_posted", "beneficiary_simulated", "beneficiary_queued", "skipped"]
    skip_reason: str | None
    movement_id: UUID | None
    destination_name: str | None = None
    transaction_id: UUID | None = None
    reversed: bool = False
    payout_status: Literal["queued", "pending", "succeeded", "failed", "reversed"] | None = None
    payout_reference: str | None = None


class RunRead(BaseModel):
    id: UUID
    pay_cycle: date
    trigger: Literal["automatic", "manual"]
    salary_kobo: int
    allocated_kobo: int
    wallet_allocated_kobo: int
    simulated_beneficiary_kobo: int
    beneficiary_payout_kobo: int
    remaining_kobo: int
    outcomes: list[OutcomeRead]
    simulated: bool = False
    executed_at: datetime
    overall_status: Literal["Successful", "Partially Completed", "Failed", "Pending"]
    wallet_posted_kobo: int
    beneficiary_transferred_kobo: int
    salary_unallocated_kobo: int


def read_run(session: Database, run: SplitRun) -> RunRead:
    credit = session.get_one(SalaryCredit, run.salary_credit_id)
    reversal = aliased(LedgerMovement)
    payout_status = func.coalesce(BeneficiaryPayout.status, TestBeneficiarySettlement.status)
    settlement_movement = func.coalesce(SplitOutcome.movement_id, TestBeneficiarySettlement.movement_id)
    rows = session.execute(select(SplitOutcome, payout_status, reversal.id, settlement_movement).outerjoin(
        BeneficiaryPayout, BeneficiaryPayout.outcome_id == SplitOutcome.id,
    ).outerjoin(
        TestBeneficiarySettlement, or_(TestBeneficiarySettlement.movement_id == SplitOutcome.movement_id,
                                       TestBeneficiarySettlement.legacy_outcome_id == SplitOutcome.id),
    ).outerjoin(
        reversal, reversal.reversal_of_id == settlement_movement,
    ).where(
        SplitOutcome.run_id == run.id, SplitOutcome.owner_id == run.owner_id,
    ).order_by(SplitOutcome.position)).all()
    payout_total = 0
    transferred = 0
    wallet_posted = 0
    pending_held = 0
    pending = False
    successes = 0
    outcomes = []
    for row, status, reversal_id, movement_id in rows:
        outcome = OutcomeRead.model_validate(row)
        outcome.movement_id = movement_id
        if reversal_id is not None and status == "succeeded":
            status = "reversed"
        if status:
            payout_total += row.allocated_kobo
            outcome.payout_status = status
            outcome.payout_reference = payout_reference(row.id)
        outcome.transaction_id = row.movement_id or row.id
        outcome.reversed = reversal_id is not None
        if not outcome.reversed and row.status == "wallet_posted":
            wallet_posted += row.allocated_kobo
            successes += 1
        if status == "succeeded":
            transferred += row.allocated_kobo
            successes += 1
        if status in {"queued", "pending"}:
            pending_held += row.allocated_kobo
            pending = True
        if row.status == "beneficiary_simulated" and status is None:
            pending = True
        outcomes.append(outcome)
    overall_status = ("Pending" if pending else "Successful" if successes == len(outcomes) and successes
                      else "Partially Completed" if successes else "Failed")
    return RunRead(
        id=run.id, pay_cycle=credit.pay_cycle, trigger=run.trigger, salary_kobo=run.salary_kobo,
        simulated=credit.reference.startswith(("demo:", "admin:", "assessment:")),
        allocated_kobo=run.wallet_allocated_kobo + run.simulated_beneficiary_kobo,
        wallet_allocated_kobo=run.wallet_allocated_kobo, simulated_beneficiary_kobo=run.simulated_beneficiary_kobo - payout_total,
        beneficiary_payout_kobo=payout_total, remaining_kobo=run.remaining_kobo, outcomes=outcomes,
        executed_at=run.created_at, overall_status=overall_status, wallet_posted_kobo=wallet_posted,
        beneficiary_transferred_kobo=transferred,
        salary_unallocated_kobo=run.salary_kobo - wallet_posted - transferred - pending_held,
    )


@router.get("/salary-credits", response_model=list[SalaryRead])
def list_salary_credits(user: User, session: Database):
    reversal = aliased(LedgerMovement)
    query = (
        select(SalaryCredit.pay_cycle, LedgerMovement.amount_kobo, LedgerMovement.posted_at,
               reversal.id, SplitRun.id, SalaryCredit.reference, FlutterwavePayment.split_error)
        .join(LedgerMovement, LedgerMovement.id == SalaryCredit.movement_id)
        .outerjoin(reversal, reversal.reversal_of_id == LedgerMovement.id)
        .outerjoin(SplitRun, SplitRun.salary_credit_id == SalaryCredit.id)
        .outerjoin(FlutterwavePayment, FlutterwavePayment.credit_id == SalaryCredit.id)
        .where(SalaryCredit.owner_id == user.id)
        .order_by(SalaryCredit.pay_cycle.desc())
    )
    return [
        SalaryRead(pay_cycle=cycle, salary_kobo=amount, posted_at=posted_at, reversed=reversal_id is not None,
                   run_id=run_id, simulated=reference.startswith(("demo:", "admin:", "assessment:")),
                   split_error=None if run_id else split_error)
        for cycle, amount, posted_at, reversal_id, run_id, reference, split_error in session.execute(query)
    ]


@router.post("/split-runs", response_model=RunRead)
def run_now(payload: RunConfirmation, request: Request, user: User, session: Database):
    try:
        settings = request.app.state.settings
        run = execute_split(session, user.id, payload.pay_cycle, preview_id=payload.preview_id,
                            test_mode=settings.uses_flutterwave_test_mode)
        session.commit()
        reconcile_run(session, request.app.state.provider_client, settings, user.id, run.id)
        return read_run(session, run)
    except ExecutionError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


@router.post("/split-runs/preview")
def review_run(payload: RunRequest, request: Request, user: User, session: Database):
    try:
        return preview_split(session, user.id, payload.pay_cycle, test_mode=request.app.state.settings.uses_flutterwave_test_mode)
    except ExecutionError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


@router.get("/split-runs", response_model=list[RunRead])
def list_runs(user: User, session: Database):
    runs = session.scalars(select(SplitRun).where(SplitRun.owner_id == user.id)
                           .order_by(SplitRun.created_at.desc(), SplitRun.id.desc())).all()
    return [read_run(session, run) for run in runs]


@router.get("/split-runs/{run_id}", response_model=RunRead)
def get_run(run_id: UUID, user: User, session: Database):
    run = session.scalar(select(SplitRun).where(SplitRun.id == run_id, SplitRun.owner_id == user.id))
    if run is None:
        raise HTTPException(status_code=404, detail="Split run not found.")
    return read_run(session, run)


@router.post("/split-runs/{run_id}/reconcile", response_model=RunRead)
def reconcile(run_id: UUID, request: Request, user: User, session: Database):
    run = session.scalar(select(SplitRun).where(SplitRun.id == run_id, SplitRun.owner_id == user.id))
    if run is None:
        raise HTTPException(404, "Split run not found.")
    reconcile_run(session, request.app.state.provider_client, request.app.state.settings, user.id, run.id)
    return read_run(session, run)
