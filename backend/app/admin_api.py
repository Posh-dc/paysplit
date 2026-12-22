from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import String, Uuid, case, cast, column, func, literal, or_, select, table, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from .api import Database, Name, User
from .execution_api import RunRead, read_run
from .flutterwave_accounts import read_shared_collection, shared_collection_for_employee
from .ledger import ExecutionError, record_confirmed_salary, wallet_balance_expression
from .ledger_models import BeneficiaryPayout, LedgerMovement, SalaryCredit, SplitOutcome, SplitRun, TestBeneficiarySettlement
from .models import MAX_TARGET_KOBO, AdminAuditEvent, AdminProfile, Beneficiary, Profile, SplitRule, Wallet
from .provider_api import ATTEMPT_DURATION
from .provider_models import FlutterwavePayment, FlutterwaveSalaryAccount, HePaidSalaryAccount, IdentityAttempt, SalaryAccount

HISTORY_LIMIT = 50


def require_admin(user: User, request: Request, response: Response) -> None:
    allowed = user.email_confirmed and user.id in request.app.state.settings.admin_user_ids
    engine = request.app.state.engine
    if engine is not None:
        try:
            with Session(engine) as session, session.begin():
                action = "admin_access_granted" if allowed else "admin_access_denied"
                session.add(AdminAuditEvent(actor_id=user.id, action=action))
        except SQLAlchemyError as exc:
            if allowed:
                raise HTTPException(503, "Admin audit storage is unavailable.") from exc
    elif allowed:
        raise HTTPException(503, "Admin audit storage is unavailable.")
    if not allowed:
        raise HTTPException(403, "PaySplit administrator access is required.")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(require_admin)])
demo_payin_router = APIRouter(prefix="/api/v1/admin", dependencies=[Depends(require_admin)])


class UserSummary(BaseModel):
    id: UUID
    joined: datetime
    masked_email: str | None
    full_name: str | None
    email: str | None
    kyc_status: str
    salary_kobo: int | None
    expected_salary_kobo: int | None
    expected_payday: int | None
    total_salary_kobo: int
    salary_bank_name: str | None
    salary_account_last_four: str | None
    salary_paid_for_cycle: bool
    salary_simulation_enabled: bool
    salary_checkout_enabled: bool = False
    salary_checkout_reason: str | None = None


class PayInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_kobo: Annotated[int, Field(strict=True, ge=1, le=MAX_TARGET_KOBO)]
    pay_cycle: date | None = None

    @field_validator("pay_cycle")
    @classmethod
    def validate_cycle(cls, value: date | None) -> date | None:
        if value is not None and value.day != 1:
            raise ValueError("Use the first day of the pay-cycle month.")
        return value


class PayInSummary(BaseModel):
    id: UUID
    reference: str
    pay_cycle: date
    amount_kobo: int
    posted_at: datetime
    reversed: bool
    run_id: UUID | None
    recorded_by: UUID | None
    split_status: str
    test_payin: bool


class PayInResult(PayInSummary):
    run: RunRead | None
    run_error: str | None
    owner_id: UUID | None = None
    provider_transaction_id: str | None = None


class SalaryAccountSummary(BaseModel):
    provider: str
    status: str
    bank_name: str | None
    account_last_four: str | None
    shared: bool = False


class RuleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    wallet_id: UUID | None
    beneficiary_id: UUID | None
    priority: int
    fixed_kobo: int | None
    percentage_bps: int | None
    status: str
    created_at: datetime


class WalletSummary(BaseModel):
    id: UUID
    name: str
    category: str
    color: str | None
    target_kobo: int | None
    balance_kobo: int
    created_at: datetime


class BeneficiarySummary(BaseModel):
    id: UUID
    name: str
    category: str
    bank_name: str
    account_last_four: str


class ExecutionSummary(BaseModel):
    id: UUID
    created_at: datetime
    pay_cycle: date
    trigger: str
    salary_kobo: int
    remaining_kobo: int
    simulated: bool


class OutcomeSummary(BaseModel):
    id: UUID
    run_id: UUID
    rule_id: UUID
    rule_name: str
    destination_type: str
    destination_id: UUID
    status: str
    payout_status: str | None
    requested_kobo: int
    allocated_kobo: int
    reversed: bool
    reversal_id: UUID | None
    reversal_posted_at: datetime | None


class UserDetail(BaseModel):
    user: UserSummary
    financially_eligible: bool
    salary_simulation_enabled: bool
    kyc_result: str
    kyc_attempt_status: str | None
    kyc_updated_at: datetime | None
    salary_accounts: list[SalaryAccountSummary]
    rules: list[RuleSummary]
    wallets: list[WalletSummary]
    beneficiaries: list[BeneficiarySummary]
    executions: list[ExecutionSummary]
    outcomes: list[OutcomeSummary]
    payins: list[PayInResult]


class ExecutionHistory(BaseModel):
    total_salary_kobo: int
    executions: list[ExecutionSummary]
    payins: list[PayInResult]
    salary_payments: list["SalaryPaymentSummary"]


class SalaryPaymentSummary(BaseModel):
    owner_id: UUID
    reference: str
    amount_kobo: int
    simulated: bool


class AdminProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    first_name: str = ""
    last_name: str = ""
    phone: str | None = None


class AdminProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: Name
    last_name: Name
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+[1-9][0-9]{7,14}$")] | None = None


def masked_email(email: str | None) -> str | None:
    if not email:
        return None
    local, _, domain = email.partition("@")
    return f"{local[:1]}•••@{domain[:1]}•••" if local and domain else None


def posted_salary():
    reversal = aliased(LedgerMovement)
    return select(SalaryCredit.owner_id, SalaryCredit.pay_cycle, LedgerMovement.amount_kobo).select_from(SalaryCredit).join(
        LedgerMovement, LedgerMovement.id == SalaryCredit.movement_id,
    ).outerjoin(reversal, reversal.reversal_of_id == LedgerMovement.id).where(reversal.id.is_(None))


def users_query(session: Session):
    attempt = select(IdentityAttempt.status, IdentityAttempt.created_at).where(
        IdentityAttempt.owner_id == Profile.id,
    ).order_by(IdentityAttempt.created_at.desc(), IdentityAttempt.reference.desc()).limit(1).correlate(Profile).lateral()
    salary = posted_salary().add_columns(func.sum(LedgerMovement.amount_kobo).over().label("total")).where(
        SalaryCredit.owner_id == Profile.id,
    ).order_by(
        SalaryCredit.pay_cycle.desc(),
    ).limit(1).correlate(Profile).lateral()
    paid = posted_salary().where(
        SalaryCredit.owner_id == Profile.id, SalaryCredit.pay_cycle == _current_pay_cycle(),
    ).correlate(Profile).exists()
    query = select(
        Profile, attempt.c.status, attempt.c.created_at, salary.c.amount_kobo, salary.c.total,
        func.coalesce(HePaidSalaryAccount.bank_name, SalaryAccount.bank_name),
        func.right(func.coalesce(HePaidSalaryAccount.account_number, SalaryAccount.account_number), 4),
        paid,
    ).select_from(Profile).outerjoin(
        attempt, true(),
    ).outerjoin(salary, true()).outerjoin(
        HePaidSalaryAccount, HePaidSalaryAccount.owner_id == Profile.id,
    ).outerjoin(SalaryAccount, SalaryAccount.owner_id == Profile.id)

    # A local demo or test database can run without Supabase's Auth schema.
    auth_access = select(func.has_table_privilege(func.to_regclass("auth.users"), "SELECT"))
    if not session.scalar(auth_access):
        return query.add_columns(literal(None, String), Profile.notification_email)
    auth_users = table(
        "users", column("id", Uuid), column("email", String), column("raw_user_meta_data", JSONB), schema="auth",
    )
    metadata = auth_users.c.raw_user_meta_data
    name = func.coalesce(
        func.nullif(func.btrim(metadata["full_name"].astext), ""),
        func.nullif(func.btrim(func.concat_ws(" ", metadata["first_name"].astext, metadata["last_name"].astext)), ""),
        func.nullif(func.btrim(metadata["name"].astext), ""),
    )
    return query.outerjoin(auth_users, auth_users.c.id == Profile.id).add_columns(
        name, func.coalesce(auth_users.c.email, Profile.notification_email),
    )


def kyc_result(profile, status, attempted_at) -> str:
    if profile.financially_eligible:
        return "Verified"
    if status == "pending":
        return "Pending" if attempted_at >= datetime.now(UTC) - ATTEMPT_DURATION else "Expired"
    return "Unsuccessful" if status == "rejected" else "Unverified"


def user_summary(profile, status, attempted_at, salary_kobo, total, bank, last_four, paid, name, email, *, enabled, checkout_enabled) -> UserSummary:
    result = kyc_result(profile, status, attempted_at)
    status = result.lower() if result in {"Verified", "Pending"} else "unverified"
    return UserSummary(
        id=profile.id, joined=profile.created_at, masked_email=masked_email(email), full_name=name, email=email,
        kyc_status=status, salary_kobo=salary_kobo, expected_salary_kobo=profile.expected_salary_kobo,
        expected_payday=profile.expected_payday, total_salary_kobo=int(total or 0),
        salary_bank_name=bank, salary_account_last_four=last_four, salary_paid_for_cycle=paid,
        salary_simulation_enabled=enabled, salary_checkout_enabled=checkout_enabled,
    )


def payin_rows(session: Database, owner_id: UUID | None = None) -> list[PayInResult]:
    reversal = aliased(LedgerMovement)
    query = select(
        SalaryCredit.id, SalaryCredit.reference, SalaryCredit.pay_cycle, LedgerMovement.amount_kobo,
        LedgerMovement.posted_at, reversal.id.label("reversal_id"), SplitRun.id.label("run_id"),
        SalaryCredit.recorded_by, SalaryCredit.owner_id, FlutterwavePayment.reference.label("provider_reference"),
        FlutterwavePayment.provider_transaction_id, FlutterwavePayment.test_mode, FlutterwavePayment.split_error,
    ).join(LedgerMovement, LedgerMovement.id == SalaryCredit.movement_id).outerjoin(
        reversal, reversal.reversal_of_id == LedgerMovement.id,
    ).outerjoin(SplitRun, SplitRun.salary_credit_id == SalaryCredit.id).outerjoin(
        FlutterwavePayment, FlutterwavePayment.credit_id == SalaryCredit.id,
    ).where(or_(
        FlutterwavePayment.reference.is_not(None),
        SalaryCredit.reference.startswith("admin:"), SalaryCredit.reference.startswith("demo:"), SalaryCredit.reference.startswith("assessment:"),
    ))
    if owner_id is not None:
        query = query.where(SalaryCredit.owner_id == owner_id)
    rows = []
    for row in session.execute(query.order_by(
        LedgerMovement.posted_at.desc(), SalaryCredit.id,
    ).limit(HISTORY_LIMIT)).mappings():
        status = "reversed" if row["reversal_id"] is not None else "completed" if row["run_id"] else "not_run"
        rows.append(PayInResult(
            id=row["id"], reference=row["provider_reference"] or row["reference"], pay_cycle=row["pay_cycle"],
            amount_kobo=row["amount_kobo"], posted_at=row["posted_at"], reversed=row["reversal_id"] is not None,
            run_id=row["run_id"], recorded_by=row["recorded_by"], split_status=status,
            test_payin=row["test_mode"] if row["provider_reference"] else True,
            owner_id=row["owner_id"],
            provider_transaction_id=str(row["provider_transaction_id"]) if row["provider_transaction_id"] is not None else None,
            run=read_run(session, session.get_one(SplitRun, row["run_id"])) if row["run_id"] else None,
            run_error=row["split_error"] if not row["run_id"] else None,
        ))
    return rows


def execution_rows(session: Database, owner_id: UUID | None = None) -> list[ExecutionSummary]:
    query = select(
        SplitRun.id, SplitRun.created_at, SalaryCredit.pay_cycle, SplitRun.trigger, SplitRun.salary_kobo, SplitRun.remaining_kobo,
        or_(SalaryCredit.reference.startswith("admin:"), SalaryCredit.reference.startswith("demo:"), SalaryCredit.reference.startswith("assessment:"), SalaryCredit.reference.startswith("flutterwave-test:")).label("simulated"),
    ).join(SalaryCredit, SalaryCredit.id == SplitRun.salary_credit_id)
    if owner_id is not None:
        query = query.where(SplitRun.owner_id == owner_id)
    return [ExecutionSummary.model_validate(row) for row in session.execute(
        query.order_by(SplitRun.created_at.desc(), SplitRun.id.desc()).limit(HISTORY_LIMIT),
    ).mappings()]


@router.get("/me")
def admin_session() -> dict[str, str]:
    return {"role": "admin"}


@router.get("/profile", response_model=AdminProfileRead)
def read_admin_profile(user: User, session: Database) -> AdminProfileRead:
    profile = session.get(AdminProfile, user.id)
    return AdminProfileRead.model_validate(profile) if profile is not None else AdminProfileRead()


@router.put("/profile", response_model=AdminProfileRead)
def update_admin_profile(payload: AdminProfileUpdate, user: User, session: Database) -> AdminProfileRead:
    values = payload.model_dump()
    statement = insert(AdminProfile).values(actor_id=user.id, **values)
    changed = session.scalar(statement.on_conflict_do_update(
        index_elements=[AdminProfile.actor_id],
        set_=values,
        where=or_(
            AdminProfile.first_name.is_distinct_from(statement.excluded.first_name),
            AdminProfile.last_name.is_distinct_from(statement.excluded.last_name),
            AdminProfile.phone.is_distinct_from(statement.excluded.phone),
        ),
    ).returning(AdminProfile.actor_id))
    if changed is not None:
        session.add(AdminAuditEvent(actor_id=user.id, action="admin_profile_updated"))
    session.commit()
    return AdminProfileRead(**values)


@router.get("/users", response_model=list[UserSummary])
def list_users(request: Request, session: Database) -> list[UserSummary]:
    settings = request.app.state.settings
    collection = read_shared_collection(settings, session) if settings.uses_shared_flutterwave_collection else None
    return [employee_summary(session, settings, row, collection)[0] for row in session.execute(
        users_query(session).where(Profile.id.not_in(settings.admin_user_ids)).order_by(Profile.created_at.desc(), Profile.id),
    )]


def employee_summary(session, settings, row, collection):
    profile = row[0]
    checkout_available = settings.salary_payment_provider == "flutterwave" and (
        settings.flutterwave_mode == "test" or settings.flutterwave_live_checkout_enabled
    )
    salary_account = None
    if settings.uses_shared_flutterwave_collection:
        account = shared_collection_for_employee(session, profile, collection)
        if account:
            salary_account = SalaryAccountSummary(provider="flutterwave", status="ready", shared=True,
                                                  bank_name=account["bank_name"], account_last_four=account["account_number"][-4:])
    elif settings.salary_payment_provider == "flutterwave":
        account = session.get(FlutterwaveSalaryAccount, profile.id)
        if account and account.test_mode == (settings.flutterwave_mode == "test"):
            number = account.account_number
            salary_account = SalaryAccountSummary(provider="flutterwave", status="ready" if number else "failed",
                                                  bank_name=account.bank_name, account_last_four=number[-4:] if number else None)
    reason = None
    if not checkout_available:
        reason = "Salary checkout is unavailable."
    elif not profile.financially_eligible:
        reason = "Complete identity and liveness verification."
    elif not profile.notification_email:
        reason = "Confirm the employee email address."
    elif not salary_account or salary_account.status != "ready":
        reason = "Complete the employee’s salary account setup."
    summary = user_summary(*row, enabled=checkout_available, checkout_enabled=reason is None)
    summary.salary_checkout_reason = reason
    if salary_account:
        summary.salary_bank_name = salary_account.bank_name
        summary.salary_account_last_four = salary_account.account_last_four
    return summary, salary_account


@router.get("/executions", response_model=ExecutionHistory)
def execution_history(session: Database) -> ExecutionHistory:
    salary = posted_salary().subquery()
    total = session.scalar(select(func.coalesce(func.sum(salary.c.amount_kobo), 0)))
    simulated = or_(SalaryCredit.reference.startswith("admin:"), SalaryCredit.reference.startswith("demo:"), SalaryCredit.reference.startswith("assessment:"), SalaryCredit.reference.startswith("flutterwave-test:"))
    recent = posted_salary().with_only_columns(
        SalaryCredit.owner_id, case((simulated, SalaryCredit.reference), else_=cast(SalaryCredit.id, String)).label("reference"),
        LedgerMovement.amount_kobo, simulated.label("simulated"),
    ).order_by(LedgerMovement.posted_at.desc(), SalaryCredit.id).limit(HISTORY_LIMIT)
    return ExecutionHistory(
        total_salary_kobo=int(total), executions=execution_rows(session), payins=payin_rows(session),
        salary_payments=[SalaryPaymentSummary.model_validate(row) for row in session.execute(recent).mappings()],
    )


@router.get("/users/{owner_id}", response_model=UserDetail)
def get_user(owner_id: UUID, request: Request, session: Database) -> UserDetail:
    row = session.execute(users_query(session).where(Profile.id == owner_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "PaySplit user not found.")
    profile, status, attempted_at = row[:3]
    settings = request.app.state.settings
    collection = read_shared_collection(settings, session) if settings.uses_shared_flutterwave_collection else None
    summary, flutterwave_account = employee_summary(session, settings, row, collection)
    accounts = [flutterwave_account] if flutterwave_account else []
    models = [("hepaid", HePaidSalaryAccount), ("paystack", SalaryAccount)]
    for provider, model in models:
        account_query = select(model.bank_name, func.right(model.account_number, 4)).where(model.owner_id == owner_id)
        bank = session.execute(account_query).one_or_none()
        if bank is not None:
            accounts.append(SalaryAccountSummary(provider=provider, status="ready" if bank[1] else "failed",
                                                 bank_name=bank[0], account_last_four=bank[1]))
    rules = session.scalars(select(SplitRule).where(SplitRule.owner_id == owner_id).order_by(
        SplitRule.priority, SplitRule.creation_order,
    ))
    wallets = session.execute(select(Wallet, wallet_balance_expression()).where(Wallet.owner_id == owner_id))
    beneficiaries = session.execute(select(
        Beneficiary.id, Beneficiary.name, Beneficiary.category, Beneficiary.bank_name, Beneficiary.account_last_four,
    ).where(Beneficiary.owner_id == owner_id)).mappings()
    executions = execution_rows(session, owner_id)
    reversal = aliased(LedgerMovement)
    outcomes = session.execute(select(
        SplitOutcome.id, SplitOutcome.run_id, SplitOutcome.rule_id, SplitOutcome.rule_name, SplitOutcome.destination_type,
        SplitOutcome.destination_id, SplitOutcome.status,
        case((TestBeneficiarySettlement.movement_id.is_not(None) & reversal.id.is_not(None), "reversed"),
             else_=func.coalesce(BeneficiaryPayout.status, TestBeneficiarySettlement.status)).label("payout_status"),
        SplitOutcome.requested_kobo, SplitOutcome.allocated_kobo,
        reversal.id.is_not(None).label("reversed"), reversal.id.label("reversal_id"),
        reversal.posted_at.label("reversal_posted_at"),
    ).outerjoin(BeneficiaryPayout, BeneficiaryPayout.outcome_id == SplitOutcome.id).outerjoin(
        TestBeneficiarySettlement, or_(TestBeneficiarySettlement.movement_id == SplitOutcome.movement_id,
                                       TestBeneficiarySettlement.legacy_outcome_id == SplitOutcome.id),
    ).outerjoin(
        reversal, reversal.reversal_of_id == func.coalesce(SplitOutcome.movement_id, TestBeneficiarySettlement.movement_id),
    ).where(
        SplitOutcome.owner_id == owner_id, SplitOutcome.run_id.in_([run.id for run in executions]),
    ).order_by(SplitOutcome.position)).mappings()
    return UserDetail(
        user=summary, financially_eligible=profile.financially_eligible,
        salary_simulation_enabled=summary.salary_simulation_enabled,
        kyc_result=kyc_result(profile, status, attempted_at), kyc_attempt_status=status, kyc_updated_at=attempted_at,
        salary_accounts=accounts, rules=[RuleSummary.model_validate(rule) for rule in rules],
        wallets=[WalletSummary(id=wallet.id, name=wallet.name, category=wallet.category, color=wallet.color,
                               target_kobo=wallet.target_kobo, balance_kobo=balance, created_at=wallet.created_at)
                 for wallet, balance in wallets],
        beneficiaries=[BeneficiarySummary.model_validate(item) for item in beneficiaries],
        executions=executions, outcomes=[OutcomeSummary.model_validate(item) for item in outcomes],
        payins=payin_rows(session, owner_id),
    )


def _current_pay_cycle() -> date:
    """Use the current Africa/Lagos month start."""
    from zoneinfo import ZoneInfo

    now = datetime.now(ZoneInfo("Africa/Lagos"))
    return now.date().replace(day=1)


@demo_payin_router.post("/users/{owner_id}/salary-payins", response_model=PayInResult)
def simulate_salary_payin(
    owner_id: UUID, payload: PayInRequest, request: Request, user: User, session: Database,
) -> PayInResult:
    """Record a test credit and run the same split engine used for confirmed payments."""
    if (request.app.state.settings.app_env != "development"
            or not request.app.state.settings.demo_mode
            or not request.app.state.settings.salary_simulation_enabled):
        raise HTTPException(404, "Salary simulation is disabled for this deployment")
    profile = session.scalar(select(Profile).where(Profile.id == owner_id).with_for_update())
    if profile is None:
        raise HTTPException(404, "PaySplit user not found.")
    if not profile.financially_eligible:
        raise HTTPException(403, "Only a verified user can receive a simulated salary pay-in.")
    pay_cycle = payload.pay_cycle or _current_pay_cycle()
    reference = f"admin:{owner_id}:{pay_cycle.isoformat()}"
    existing = session.scalar(select(SalaryCredit.id).where(SalaryCredit.reference == reference))
    try:
        credit, run, run_error = record_confirmed_salary(
            session, owner_id, reference, pay_cycle, payload.amount_kobo, recorded_by=user.id,
        )
        if existing is None:
            session.add(AdminAuditEvent(actor_id=user.id, action="salary_payin_recorded"))
        session.commit()
    except ExecutionError as exc:
        session.rollback()
        raise HTTPException(exc.status, str(exc)) from None

    movement = session.get_one(LedgerMovement, credit.movement_id)
    reversal = session.scalar(select(LedgerMovement.id).where(LedgerMovement.reversal_of_id == movement.id))
    status = "reversed" if reversal is not None else "completed" if run is not None else "not_run"
    return PayInResult(
        id=credit.id, reference=credit.reference, pay_cycle=credit.pay_cycle, amount_kobo=movement.amount_kobo,
        posted_at=movement.posted_at, reversed=reversal is not None, run_id=run.id if run else None,
        recorded_by=credit.recorded_by, split_status=status, test_payin=True,
        run=read_run(session, run) if run else None, run_error=run_error,
    )
