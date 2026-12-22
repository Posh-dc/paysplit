from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .allocation import allocate
from .api import Database, Name, User, ensure_profile
from .hepaid import seal_destination
from .ledger_models import BeneficiaryPayout, SplitOutcome
from .models import BASIS_POINTS, MAX_TARGET_KOBO, Beneficiary, Profile, SplitRule, Wallet
from .paystack import ProviderError

router = APIRouter(prefix="/api/v1", tags=["beneficiaries and splits"])
AccountNumber = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
BankName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\p{Cc}]+$")]
Narration = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80, pattern=r"^[^\p{Cc}]*$")]
BeneficiaryCategory = Literal["Family", "Personal", "Rent", "Utilities", "Education", "Bills", "Other",
                              "Vacation", "Emergency", "Investment", "Savings"]


class BeneficiaryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    category: BeneficiaryCategory
    bank_name: BankName
    narration: Narration | None = None


class BeneficiaryCreate(BeneficiaryWrite):
    account_number: AccountNumber
    bank_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{3,8}$")] | None = None


class BeneficiaryUpdate(BeneficiaryWrite):
    account_number: AccountNumber | None = None
    bank_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{3,8}$")] | None = None


class BeneficiaryRead(BeneficiaryWrite):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_last_four: str
    payout_ready: bool
    created_at: datetime


class RuleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    wallet_id: UUID | None = None
    beneficiary_id: UUID | None = None
    priority: Annotated[int, Field(strict=True, ge=1, le=10)]
    fixed_kobo: Annotated[int, Field(strict=True, ge=1, le=MAX_TARGET_KOBO)] | None = None
    percentage_bps: Annotated[int, Field(strict=True, ge=1, le=BASIS_POINTS)] | None = None

    @model_validator(mode="after")
    def validate_choices(self) -> Self:
        if (self.wallet_id is None) == (self.beneficiary_id is None):
            raise ValueError("Choose exactly one wallet or beneficiary.")
        if (self.fixed_kobo is None) == (self.percentage_bps is None):
            raise ValueError("Choose exactly one fixed amount or percentage.")
        return self


class RuleCommand(RuleWrite):
    confirm_activation: Annotated[bool, Field(strict=True)] = False


class RuleRead(RuleWrite):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: Literal["draft", "active", "paused"]
    created_at: datetime


class RuleStatusWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["draft", "active", "paused"]
    confirm_activation: Annotated[bool, Field(strict=True)] = False


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    salary_kobo: Annotated[int, Field(strict=True, ge=0, le=MAX_TARGET_KOBO)]
    rule_ids: list[UUID]

    @field_validator("rule_ids")
    @classmethod
    def unique_rules(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Select each saved rule only once.")
        return value


class PreviewAllocation(BaseModel):
    rule_id: UUID
    name: str
    priority: int
    requested_kobo: int
    projected_kobo: int
    status: Literal["projected", "skipped"]
    skip_reason: Literal["insufficient_funds"] | None = None


class PreviewRead(BaseModel):
    currency: Literal["NGN"] = "NGN"
    salary_kobo: int
    remaining_kobo: int
    allocations: list[PreviewAllocation]


def owned_record(session: Database, model, record_id: UUID, owner_id: UUID, label: str):
    record = session.scalar(select(model).where(model.id == record_id, model.owner_id == owner_id))
    if record is None:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return record


@router.get("/beneficiaries", response_model=list[BeneficiaryRead])
def list_beneficiaries(user: User, session: Database):
    query = select(Beneficiary).where(Beneficiary.owner_id == user.id).order_by(Beneficiary.created_at.desc(), Beneficiary.id)
    return list(session.scalars(query))


@router.post("/beneficiaries", response_model=BeneficiaryRead, status_code=201)
def create_beneficiary(payload: BeneficiaryCreate, request: Request, user: User, session: Database):
    ensure_profile(session, user.id)
    record = Beneficiary(
        owner_id=user.id, account_last_four=payload.account_number[-4:],
        payout_destination=encrypted_recipient(request, payload),
        **payload.model_dump(exclude={"account_number", "bank_code"}),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


@router.get("/beneficiaries/{record_id}", response_model=BeneficiaryRead)
def read_beneficiary(record_id: UUID, user: User, session: Database):
    return owned_record(session, Beneficiary, record_id, user.id, "Beneficiary")


@router.put("/beneficiaries/{record_id}", response_model=BeneficiaryRead)
def update_beneficiary(record_id: UUID, payload: BeneficiaryUpdate, request: Request, user: User, session: Database):
    session.scalar(select(Profile.id).where(Profile.id == user.id).with_for_update())
    record = owned_record(session, Beneficiary, record_id, user.id, "Beneficiary")
    destination = encrypted_recipient(request, payload)
    if payload.account_number is not None or record.name != payload.name or record.bank_name != payload.bank_name:
        record.payout_destination = destination
    for key, value in payload.model_dump(exclude={"account_number", "bank_code"}).items():
        setattr(record, key, value)
    if payload.account_number is not None:
        record.account_last_four = payload.account_number[-4:]
    session.commit()
    return record


@router.delete("/beneficiaries/{record_id}", status_code=204)
def delete_beneficiary(record_id: UUID, user: User, session: Database):
    session.scalar(select(Profile.id).where(Profile.id == user.id).with_for_update())
    record = owned_record(session, Beneficiary, record_id, user.id, "Beneficiary")
    if session.scalar(select(SplitRule.id).where(SplitRule.owner_id == user.id, SplitRule.beneficiary_id == record_id)):
        raise HTTPException(409, "Remove the linked split rule before removing this beneficiary.")
    unsettled = session.scalar(select(BeneficiaryPayout.outcome_id).join(
        SplitOutcome, SplitOutcome.id == BeneficiaryPayout.outcome_id,
    ).where(SplitOutcome.owner_id == user.id, SplitOutcome.destination_type == "beneficiary",
            SplitOutcome.destination_id == record_id, BeneficiaryPayout.status.in_(("queued", "pending"))).limit(1))
    if unsettled:
        raise HTTPException(409, "Wait for the pending transfer to be resolved before removing this beneficiary.")
    session.delete(record)
    session.commit()
    return Response(status_code=204)


def encrypted_recipient(request: Request, payload: BeneficiaryCreate | BeneficiaryUpdate) -> bytes | None:
    if payload.bank_code is None:
        return None
    if not payload.account_number:
        raise HTTPException(422, "Enter the complete test account number with its bank code.")
    settings = request.app.state.settings
    if settings.salary_payment_provider != "hepaid":
        raise HTTPException(409, "HePaid payout details require the HePaid sandbox.")
    try:
        return seal_destination(settings, payload.account_number, payload.bank_code, payload.name)
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None


@router.get("/split-rules", response_model=list[RuleRead])
def list_rules(user: User, session: Database):
    query = select(SplitRule).where(SplitRule.owner_id == user.id).order_by(SplitRule.priority, SplitRule.creation_order)
    return list(session.scalars(query))


def activate_rule(rule: SplitRule, profile: Profile | None, confirmed: bool) -> None:
    if not profile or not profile.financially_eligible:
        raise HTTPException(403, "Complete identity and liveness verification to activate a rule.")
    if not confirmed:
        raise HTTPException(409, "Review the split rule and confirm its activation.")
    rule.status = "active"


def save_rule(rule: SplitRule, payload: RuleCommand, user: User, session: Database) -> SplitRule:
    profile = session.get(Profile, user.id)
    if payload.wallet_id is not None:
        owned_record(session, Wallet, payload.wallet_id, user.id, "Wallet")
    else:
        owned_record(session, Beneficiary, payload.beneficiary_id, user.id, "Beneficiary")
    if payload.confirm_activation:
        activate_rule(rule, profile, confirmed=True)
    for key, value in payload.model_dump(exclude={"confirm_activation"}).items():
        setattr(rule, key, value)
    if profile is not None:
        profile.setup_completed = True
        profile.first_rule_created = True
    session.add(rule)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint in {"split_rule_one_per_wallet", "split_rule_one_per_beneficiary"}:
            raise HTTPException(status_code=409, detail="This destination already has a split rule.") from exc
        raise
    return rule


@router.post("/split-rules", response_model=RuleRead, status_code=201)
def create_rule(payload: RuleCommand, user: User, session: Database):
    session.scalar(select(Profile.id).where(Profile.id == user.id).with_for_update())
    return save_rule(SplitRule(owner_id=user.id, status="draft"), payload, user, session)


@router.post("/split-rules/preview", response_model=PreviewRead)
def preview_rules(payload: PreviewRequest, user: User, session: Database):
    query = (
        select(SplitRule)
        .where(SplitRule.owner_id == user.id, SplitRule.id.in_(payload.rule_ids))
        .order_by(SplitRule.priority, SplitRule.creation_order)
    )
    rules = list(session.scalars(query))
    if len(rules) != len(payload.rule_ids):
        raise HTTPException(status_code=404, detail="One or more selected split rules were not found.")

    planned = allocate(payload.salary_kobo, rules)
    allocations = [
        PreviewAllocation(
            rule_id=row.rule.id, name=row.rule.name, priority=row.rule.priority,
            requested_kobo=row.requested_kobo, projected_kobo=row.projected_kobo,
            status="projected" if row.projected_kobo == row.requested_kobo else "skipped",
            skip_reason=None if row.projected_kobo == row.requested_kobo else "insufficient_funds",
        )
        for row in planned
    ]
    remaining = payload.salary_kobo - sum(row.projected_kobo for row in planned)
    return PreviewRead(salary_kobo=payload.salary_kobo, remaining_kobo=remaining, allocations=allocations)


@router.get("/split-rules/{record_id}", response_model=RuleRead)
def read_rule(record_id: UUID, user: User, session: Database):
    return owned_record(session, SplitRule, record_id, user.id, "Split rule")


@router.put("/split-rules/{record_id}", response_model=RuleRead)
def update_rule(record_id: UUID, payload: RuleCommand, user: User, session: Database):
    session.scalar(select(Profile.id).where(Profile.id == user.id).with_for_update())
    rule = owned_record(session, SplitRule, record_id, user.id, "Split rule")
    return save_rule(rule, payload, user, session)


@router.put("/split-rules/{record_id}/status", response_model=RuleRead)
def update_rule_status(record_id: UUID, payload: RuleStatusWrite, user: User, session: Database):
    profile = session.scalar(select(Profile).where(Profile.id == user.id).with_for_update())
    rule = owned_record(session, SplitRule, record_id, user.id, "Split rule")
    if payload.status == "active":
        activate_rule(rule, profile, payload.confirm_activation)
    else:
        rule.status = payload.status
    session.commit()
    return rule


@router.delete("/split-rules/{record_id}", status_code=204)
def delete_rule(record_id: UUID, user: User, session: Database):
    session.scalar(select(Profile.id).where(Profile.id == user.id).with_for_update())
    rule = owned_record(session, SplitRule, record_id, user.id, "Split rule")
    session.delete(rule)
    session.commit()
    return Response(status_code=204)
