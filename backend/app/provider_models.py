from datetime import date, datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, SmallInteger, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class IdentityAttempt(Base):
    __tablename__ = "identity_attempts"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'verified', 'rejected')", name="identity_attempt_status"),
    )

    reference: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), index=True)
    widget_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SalaryAccount(Base):
    __tablename__ = "salary_accounts"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed' AND provider_id IS NULL AND customer_code IS NULL AND account_number IS NULL "
            "AND bank_name IS NULL AND account_name IS NULL) OR "
            "(status = 'ready' AND provider_id IS NOT NULL AND customer_code IS NOT NULL "
            "AND account_number IS NOT NULL AND bank_name IS NOT NULL AND account_name IS NOT NULL)",
            name="salary_account_status_details",
        ),
        CheckConstraint("account_number ~ '^[0-9]{10}$'", name="salary_account_number_format"),
    )

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(8))
    provider_id: Mapped[str | None] = mapped_column(String(30), unique=True)
    customer_code: Mapped[str | None] = mapped_column(String(80), unique=True)
    account_number: Mapped[str | None] = mapped_column(String(10), unique=True)
    bank_name: Mapped[str | None] = mapped_column(String(120))
    account_name: Mapped[str | None] = mapped_column(String(160))


class HePaidSalaryAccount(Base):
    __tablename__ = "hepaid_salary_accounts"
    __table_args__ = (
        CheckConstraint("account_number ~ '^[0-9]{10}$'", name="hepaid_salary_account_number_format"),
    )

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), primary_key=True)
    provider_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    account_number: Mapped[str] = mapped_column(String(10), unique=True)
    bank_name: Mapped[str] = mapped_column(String(120))
    account_name: Mapped[str] = mapped_column(String(160))


class MonnifySalaryAccount(Base):
    __tablename__ = "monnify_salary_accounts"
    __table_args__ = (
        CheckConstraint("account_number ~ '^[0-9]{10}$'", name="monnify_salary_account_number_format"),
    )

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), primary_key=True)
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    account_number: Mapped[str] = mapped_column(String(10), unique=True)
    bank_name: Mapped[str] = mapped_column(String(120))
    account_name: Mapped[str] = mapped_column(String(160))


class FlutterwaveSalaryAccount(Base):
    __tablename__ = "flutterwave_salary_accounts"

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), primary_key=True)
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    account_number: Mapped[str] = mapped_column(String(10), unique=True)
    bank_name: Mapped[str] = mapped_column(String(120))
    account_name: Mapped[str] = mapped_column(String(160))
    provider_reference: Mapped[str | None] = mapped_column(String(100))
    test_mode: Mapped[bool] = mapped_column(Boolean, default=True)


class FlutterwaveProvision(Base):
    __tablename__ = "flutterwave_provisions"

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"), primary_key=True)
    test_mode: Mapped[bool] = mapped_column(Boolean, primary_key=True)
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    dispatched: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100))
    identity_digest: Mapped[str | None] = mapped_column(String(64))


class FlutterwaveTestCollection(Base):
    __tablename__ = "flutterwave_test_collection"
    __table_args__ = (
        CheckConstraint("id = 1", name="flutterwave_test_collection_singleton"),
        CheckConstraint("account_number ~ '^[0-9]{10}$'", name="flutterwave_test_collection_number_format"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    reference: Mapped[str] = mapped_column(String(100))
    dispatched: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100))
    account_number: Mapped[str | None] = mapped_column(String(10))
    bank_name: Mapped[str | None] = mapped_column(String(120))


class FlutterwavePayment(Base):
    __tablename__ = "flutterwave_payments"
    __table_args__ = (UniqueConstraint("owner_id", "pay_cycle", name="flutterwave_payment_owner_cycle"),)

    reference: Mapped[str] = mapped_column(String(100), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    account_number: Mapped[str] = mapped_column(String(10))
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    pay_cycle: Mapped[date] = mapped_column(Date)
    checkout_url: Mapped[str | None] = mapped_column(String(500))
    provider_transaction_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    credit_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("paysplit.salary_credits.id"), unique=True)
    test_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    split_error: Mapped[str | None] = mapped_column(String(250))
