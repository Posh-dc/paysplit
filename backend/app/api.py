from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .ledger import wallet_balance_expression
from .auth import AuthenticatedUser, get_current_user
from .models import MAX_TARGET_KOBO, Notification, Profile, SplitRule, Wallet
from .notifications import remember_notification_email

router = APIRouter(prefix="/api/v1")
Category = Literal["Vacation", "Emergency", "Investment", "Savings", "Bills", "Personal", "Rent", "Education", "Travel", "Other"]
Color = Literal["Green", "Blue", "Orange", "Purple", "Black"]


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=45, pattern=r"^[^\p{Cc}]+$")]


class WalletCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    category: Category
    target_kobo: Annotated[int, Field(strict=True, ge=1, le=MAX_TARGET_KOBO)] | None = None
    color: Color | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240, pattern=r"^[^\p{Cc}]*$")] | None = None


class WalletRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    category: Category
    target_kobo: int | None
    balance_kobo: int
    currency: Literal["NGN"]
    color: Color | None
    description: str | None
    created_at: datetime


class ProfileRead(BaseModel):
    id: UUID
    email: str | None
    created_at: datetime
    setup_completed: bool
    first_rule_created: bool


def get_db(request: Request) -> Iterator[Session]:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="The database is not configured.")
    with Session(engine, expire_on_commit=False) as session:
        yield session


User = Annotated[AuthenticatedUser, Depends(get_current_user)]
Database = Annotated[Session, Depends(get_db)]


def ensure_profile(session: Session, user_id: UUID) -> None:
    session.execute(insert(Profile).values(id=user_id).on_conflict_do_nothing(index_elements=[Profile.id]))


@router.get("/me", response_model=ProfileRead)
def read_profile(user: User, session: Database) -> ProfileRead:
    ensure_profile(session, user.id)
    remember_notification_email(session, user)
    profile = session.get_one(Profile, user.id)
    if (not profile.setup_completed or not profile.first_rule_created) and session.scalar(
        select(SplitRule.id).where(SplitRule.owner_id == user.id).limit(1)
    ):
        profile.setup_completed = True
        profile.first_rule_created = True
    session.commit()
    return ProfileRead(id=profile.id, email=user.email, created_at=profile.created_at,
                       setup_completed=profile.setup_completed, first_rule_created=profile.first_rule_created)


@router.put("/me/setup-completion", status_code=204)
def complete_setup(user: User, session: Database):
    ensure_profile(session, user.id)
    session.execute(update(Profile).where(Profile.id == user.id).values(setup_completed=True))
    session.commit()


class PaydaySetting(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_payday: Annotated[int, Field(strict=True, ge=1, le=31)] | None


@router.get("/me/payday", response_model=PaydaySetting)
def read_payday(user: User, session: Database) -> PaydaySetting:
    day = session.scalar(select(Profile.expected_payday).where(Profile.id == user.id))
    return PaydaySetting(expected_payday=day)


@router.put("/me/payday", response_model=PaydaySetting)
def update_payday(payload: PaydaySetting, user: User, session: Database) -> PaydaySetting:
    ensure_profile(session, user.id)
    session.execute(update(Profile).where(Profile.id == user.id).values(expected_payday=payload.expected_payday))
    session.commit()
    return payload


class SalaryPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_payday: Annotated[int, Field(strict=True, ge=1, le=31)] | None = None
    expected_salary_kobo: Annotated[int, Field(strict=True, ge=1, le=MAX_TARGET_KOBO)] | None = None


@router.get("/me/salary-preferences", response_model=SalaryPreferences)
def read_salary_preferences(user: User, session: Database) -> SalaryPreferences:
    row = session.execute(select(Profile.expected_payday, Profile.expected_salary_kobo).where(
        Profile.id == user.id,
    )).one_or_none()
    return SalaryPreferences(
        expected_payday=row[0] if row else None,
        expected_salary_kobo=row[1] if row else None,
    )


@router.put("/me/salary-preferences", response_model=SalaryPreferences)
def update_salary_preferences(payload: SalaryPreferences, user: User, session: Database) -> SalaryPreferences:
    ensure_profile(session, user.id)
    session.execute(update(Profile).where(Profile.id == user.id).values(
        expected_payday=payload.expected_payday,
        expected_salary_kobo=payload.expected_salary_kobo,
    ))
    session.commit()
    return payload


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Literal["verification_result", "salary_received", "split_completed", "payout_failed", "assessment_deposit"]
    source_id: UUID
    title: str
    message: str
    created_at: datetime


class NotificationPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    split_alerts_enabled: bool


@router.get("/me/notification-preferences", response_model=NotificationPreferences)
def read_notification_preferences(user: User, session: Database):
    ensure_profile(session, user.id)
    profile = session.get_one(Profile, user.id)
    session.commit()
    return NotificationPreferences(split_alerts_enabled=profile.split_alerts_enabled)


@router.put("/me/notification-preferences", response_model=NotificationPreferences)
def update_notification_preferences(payload: NotificationPreferences, user: User, session: Database):
    ensure_profile(session, user.id)
    session.execute(update(Profile).where(Profile.id == user.id).values(split_alerts_enabled=payload.split_alerts_enabled))
    session.commit()
    return payload


@router.get("/notifications", response_model=list[NotificationRead])
def list_notifications(user: User, session: Database) -> list[Notification]:
    return list(session.scalars(select(Notification).join(Profile, Profile.id == Notification.owner_id).where(
                                    Notification.owner_id == user.id,
                                    or_(Notification.kind != "split_completed", Profile.split_alerts_enabled))
                                .order_by(Notification.created_at.desc(), Notification.id.desc())))


@router.get("/wallets", response_model=list[WalletRead])
def list_wallets(user: User, session: Database) -> list[WalletRead]:
    query = (
        select(Wallet, wallet_balance_expression())
        .where(Wallet.owner_id == user.id)
        .order_by(Wallet.created_at.desc(), Wallet.id)
    )
    return [wallet_read(wallet, int(balance)) for wallet, balance in session.execute(query)]


def wallet_read(wallet: Wallet, balance: int) -> WalletRead:
    return WalletRead(
        id=wallet.id, name=wallet.name, category=wallet.category, target_kobo=wallet.target_kobo,
        balance_kobo=balance, currency=wallet.currency, color=wallet.color, created_at=wallet.created_at,
        description=wallet.description,
    )


@router.post("/wallets", response_model=WalletRead, status_code=status.HTTP_201_CREATED)
def create_wallet(payload: WalletCreate, user: User, session: Database) -> WalletRead:
    ensure_profile(session, user.id)
    wallet = Wallet(owner_id=user.id, **payload.model_dump())
    session.add(wallet)
    session.commit()
    session.refresh(wallet)
    return wallet_read(wallet, 0)


@router.put("/wallets/{wallet_id}", response_model=WalletRead)
def update_wallet(wallet_id: UUID, payload: WalletCreate, user: User, session: Database) -> WalletRead:
    statement = (
        update(Wallet)
        .where(Wallet.id == wallet_id, Wallet.owner_id == user.id)
        .values(**payload.model_dump(exclude={"description"} if "description" not in payload.model_fields_set else set()))
        .returning(Wallet, wallet_balance_expression())
    )
    result = session.execute(statement).one_or_none()
    if result is None:
        raise HTTPException(status_code=404, detail="Wallet not found.")
    wallet, balance = result
    session.commit()
    return wallet_read(wallet, int(balance))
