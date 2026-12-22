from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Identity, LargeBinary, MetaData, SmallInteger, String, UniqueConstraint, Uuid, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "paysplit"
MAX_TARGET_KOBO = 100_000_000_000
BASIS_POINTS = 10_000


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("expected_payday BETWEEN 1 AND 31", name="profile_expected_payday_range"),
        CheckConstraint("expected_salary_kobo BETWEEN 1 AND 100000000000", name="profile_expected_salary_range"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    financially_eligible: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    setup_completed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    first_rule_created: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    shared_salary_setup_completed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    split_alerts_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    notification_email: Mapped[str | None] = mapped_column(String(254))
    expected_payday: Mapped[int | None] = mapped_column(SmallInteger)
    expected_salary_kobo: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminProfile(Base):
    __tablename__ = "admin_profiles"

    actor_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    first_name: Mapped[str] = mapped_column(String(45))
    last_name: Mapped[str] = mapped_column(String(45))
    phone: Mapped[str | None] = mapped_column(String(16))


class AdminAuditEvent(Base):
    __tablename__ = "admin_audit_events"
    __table_args__ = (CheckConstraint(
        "action IN ('admin_access_granted', 'admin_access_denied', 'admin_profile_updated', "
        "'salary_payin_recorded')",
        name="admin_audit_event_action",
    ),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    action: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("kind", "source_id", name="notification_event_key"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[UUID] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Wallet(Base):
    __tablename__ = "wallets"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 45", name="wallet_name_length"),
        UniqueConstraint("owner_id", "id", name="wallet_owner_id_key"),
        CheckConstraint("currency = 'NGN'", name="wallet_currency"),
        CheckConstraint(f"target_kobo BETWEEN 1 AND {MAX_TARGET_KOBO}", name="wallet_target_range"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), index=True)
    name: Mapped[str] = mapped_column(String(45))
    category: Mapped[str] = mapped_column(String(16))
    target_kobo: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'NGN'"))
    color: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Beneficiary(Base):
    __tablename__ = "beneficiaries"
    __table_args__ = (
        UniqueConstraint("owner_id", "id", name="beneficiary_owner_id_key"),
        CheckConstraint("account_last_four ~ '^[0-9]{4}$'", name="beneficiary_last_four"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    name: Mapped[str] = mapped_column(String(45))
    category: Mapped[str] = mapped_column(String(16))
    bank_name: Mapped[str] = mapped_column(String(60))
    account_last_four: Mapped[str] = mapped_column(String(4))
    payout_destination: Mapped[bytes | None] = mapped_column(LargeBinary)

    @property
    def payout_ready(self) -> bool:
        return self.payout_destination is not None
    narration: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SplitRule(Base):
    __tablename__ = "split_rules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner_id", "wallet_id"], ["paysplit.wallets.owner_id", "paysplit.wallets.id"],
            name="split_rule_owned_wallet_fk",
        ),
        ForeignKeyConstraint(
            ["owner_id", "beneficiary_id"], ["paysplit.beneficiaries.owner_id", "paysplit.beneficiaries.id"],
            name="split_rule_owned_beneficiary_fk",
        ),
        UniqueConstraint("wallet_id", name="split_rule_one_per_wallet"),
        UniqueConstraint("beneficiary_id", name="split_rule_one_per_beneficiary"),
        CheckConstraint(
            "(wallet_id IS NULL) <> (beneficiary_id IS NULL)", name="split_rule_one_destination",
        ),
        CheckConstraint("priority BETWEEN 1 AND 10", name="split_rule_priority"),
        CheckConstraint(
            f"(fixed_kobo IS NOT NULL AND fixed_kobo BETWEEN 1 AND {MAX_TARGET_KOBO} AND percentage_bps IS NULL) OR "
            f"(fixed_kobo IS NULL AND percentage_bps IS NOT NULL AND percentage_bps BETWEEN 1 AND {BASIS_POINTS})",
            name="split_rule_one_allocation",
        ),
        CheckConstraint("status IN ('draft', 'active', 'paused')", name="split_rule_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), index=True)
    name: Mapped[str] = mapped_column(String(45))
    wallet_id: Mapped[UUID | None] = mapped_column(Uuid)
    beneficiary_id: Mapped[UUID | None] = mapped_column(Uuid)
    priority: Mapped[int] = mapped_column(SmallInteger)
    fixed_kobo: Mapped[int | None] = mapped_column(BigInteger)
    percentage_bps: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(12), server_default=text("'draft'"))
    creation_order: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
