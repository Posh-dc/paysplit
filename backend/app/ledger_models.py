from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, LargeBinary, SmallInteger, String, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("owner_id", "id", name="ledger_account_owner_id_key"),
        UniqueConstraint("wallet_id", name="ledger_one_account_per_wallet"),
        Index("ledger_one_account_per_owner_kind", "owner_id", "kind", unique=True, postgresql_where=text("wallet_id IS NULL")),
        ForeignKeyConstraint(["owner_id", "wallet_id"], ["paysplit.wallets.owner_id", "paysplit.wallets.id"]),
        CheckConstraint(
            "(kind = 'wallet' AND wallet_id IS NOT NULL) OR "
            "(kind IN ('salary', 'clearing', 'payout') AND wallet_id IS NULL)",
            name="ledger_account_kind",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    kind: Mapped[str] = mapped_column(String(12))
    wallet_id: Mapped[UUID | None] = mapped_column(Uuid)


class LedgerMovement(Base):
    """A journal record persists both equal legs, exposed through the ledger_entries view."""

    __tablename__ = "ledger_movements"
    __table_args__ = (
        UniqueConstraint("owner_id", "id", name="ledger_movement_owner_id_key"),
        UniqueConstraint("owner_id", "id", "debit_account_id", "credit_account_id", "amount_kobo", name="ledger_reversal_target_key"),
        UniqueConstraint("reversal_of_id", name="ledger_single_reversal"),
        ForeignKeyConstraint(["owner_id", "debit_account_id"], ["paysplit.ledger_accounts.owner_id", "paysplit.ledger_accounts.id"]),
        ForeignKeyConstraint(["owner_id", "credit_account_id"], ["paysplit.ledger_accounts.owner_id", "paysplit.ledger_accounts.id"]),
        ForeignKeyConstraint(
            ["owner_id", "reversal_of_id", "credit_account_id", "debit_account_id", "amount_kobo"],
            ["paysplit.ledger_movements.owner_id", "paysplit.ledger_movements.id", "paysplit.ledger_movements.debit_account_id", "paysplit.ledger_movements.credit_account_id", "paysplit.ledger_movements.amount_kobo"],
            name="ledger_reversal_mirrors_original",
        ),
        CheckConstraint("amount_kobo > 0", name="ledger_movement_positive"),
        CheckConstraint("debit_account_id <> credit_account_id", name="ledger_distinct_accounts"),
        CheckConstraint(
            "(kind IN ('salary_credit', 'wallet_allocation', 'payout_reserve') AND reversal_of_id IS NULL) OR "
            "(kind = 'reversal' AND reversal_of_id IS NOT NULL AND reversal_of_id <> id)",
            name="ledger_movement_kind",
        ),
        Index("ledger_movements_debit_account", "debit_account_id"),
        Index("ledger_movements_credit_account", "credit_account_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    debit_account_id: Mapped[UUID] = mapped_column(Uuid)
    credit_account_id: Mapped[UUID] = mapped_column(Uuid)
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(20))
    reversal_of_id: Mapped[UUID | None] = mapped_column(Uuid)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SalaryCredit(Base):
    __tablename__ = "salary_credits"
    __table_args__ = (
        UniqueConstraint("owner_id", "id", name="salary_credit_owner_id_key"),
        UniqueConstraint("reference", name="salary_credit_reference_key"),
        UniqueConstraint("owner_id", "pay_cycle", name="salary_credit_owner_cycle_key"),
        UniqueConstraint("movement_id", name="salary_credit_movement_key"),
        ForeignKeyConstraint(["owner_id", "movement_id"], ["paysplit.ledger_movements.owner_id", "paysplit.ledger_movements.id"]),
        CheckConstraint("extract(day FROM pay_cycle) = 1", name="salary_credit_month_start"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    reference: Mapped[str] = mapped_column(String(120))
    pay_cycle: Mapped[date] = mapped_column(Date)
    movement_id: Mapped[UUID] = mapped_column(Uuid)
    recorded_by: Mapped[UUID | None] = mapped_column(Uuid)


class SplitRun(Base):
    __tablename__ = "split_runs"
    __table_args__ = (
        UniqueConstraint("salary_credit_id", name="split_run_one_per_salary_credit"),
        UniqueConstraint("owner_id", "id", name="split_run_owner_id_key"),
        ForeignKeyConstraint(["owner_id", "salary_credit_id"], ["paysplit.salary_credits.owner_id", "paysplit.salary_credits.id"]),
        CheckConstraint("trigger IN ('automatic', 'manual')", name="split_run_trigger"),
        CheckConstraint(
            "salary_kobo > 0 AND wallet_allocated_kobo >= 0 AND simulated_beneficiary_kobo >= 0 AND "
            "remaining_kobo >= 0 AND salary_kobo = wallet_allocated_kobo + simulated_beneficiary_kobo + remaining_kobo",
            name="split_run_amounts",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("paysplit.profiles.id"))
    salary_credit_id: Mapped[UUID] = mapped_column(Uuid)
    trigger: Mapped[str] = mapped_column(String(12))
    salary_kobo: Mapped[int] = mapped_column(BigInteger)
    wallet_allocated_kobo: Mapped[int] = mapped_column(BigInteger)
    simulated_beneficiary_kobo: Mapped[int] = mapped_column(BigInteger)
    remaining_kobo: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SplitOutcome(Base):
    __tablename__ = "split_outcomes"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "run_id"], ["paysplit.split_runs.owner_id", "paysplit.split_runs.id"]),
        ForeignKeyConstraint(["owner_id", "movement_id"], ["paysplit.ledger_movements.owner_id", "paysplit.ledger_movements.id"]),
        UniqueConstraint("run_id", "rule_id", name="split_outcome_one_per_rule"),
        UniqueConstraint("run_id", "position", name="split_outcome_order"),
        UniqueConstraint("owner_id", "id", name="split_outcome_owner_id_key"),
        UniqueConstraint("movement_id", name="split_outcome_one_per_movement"),
        CheckConstraint("destination_type IN ('wallet', 'beneficiary')", name="split_outcome_destination_type"),
        CheckConstraint(
            "requested_kobo >= 0 AND allocated_kobo >= 0 AND ("
            "(status = 'skipped' AND allocated_kobo = 0 AND skip_reason IS NOT NULL AND movement_id IS NULL) OR "
            "(status = 'wallet_posted' AND destination_type = 'wallet' AND allocated_kobo = requested_kobo "
            "AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NOT NULL) OR "
            "(status = 'beneficiary_queued' AND destination_type = 'beneficiary' "
            "AND allocated_kobo = requested_kobo AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NOT NULL) OR "
            "(status = 'beneficiary_simulated' AND destination_type = 'beneficiary' "
            "AND allocated_kobo = requested_kobo AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NULL))",
            name="split_outcome_amounts",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid)
    run_id: Mapped[UUID] = mapped_column(Uuid)
    rule_id: Mapped[UUID] = mapped_column(Uuid)
    rule_name: Mapped[str] = mapped_column(String(45))
    destination_type: Mapped[str] = mapped_column(String(12))
    destination_id: Mapped[UUID] = mapped_column(Uuid)
    destination_name: Mapped[str | None] = mapped_column(String(45))
    priority: Mapped[int] = mapped_column(SmallInteger)
    position: Mapped[int] = mapped_column(BigInteger)
    requested_kobo: Mapped[int] = mapped_column(BigInteger)
    available_kobo: Mapped[int | None] = mapped_column(BigInteger)
    allocated_kobo: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(24))
    skip_reason: Mapped[str | None] = mapped_column(String(24))
    movement_id: Mapped[UUID | None] = mapped_column(Uuid)


class BeneficiaryPayout(Base):
    __tablename__ = "beneficiary_payouts"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "outcome_id"], ["paysplit.split_outcomes.owner_id", "paysplit.split_outcomes.id"]),
        CheckConstraint("status IN ('queued', 'pending', 'succeeded', 'failed', 'reversed')", name="beneficiary_payout_status"),
    )

    outcome_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    destination: Mapped[bytes] = mapped_column(LargeBinary)
    provider_id: Mapped[UUID | None] = mapped_column(Uuid, unique=True)
    status: Mapped[str] = mapped_column(String(12), server_default=text("'queued'"))


class TestBeneficiarySettlement(Base):
    """A completed Test Mode payout, with no external fund movement."""

    __tablename__ = "test_beneficiary_settlements"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "movement_id"], ["paysplit.ledger_movements.owner_id", "paysplit.ledger_movements.id"]),
        ForeignKeyConstraint(["owner_id", "legacy_outcome_id"], ["paysplit.split_outcomes.owner_id", "paysplit.split_outcomes.id"],
                             name="test_beneficiary_settlement_outcome_fk"),
        UniqueConstraint("legacy_outcome_id", name="test_beneficiary_settlement_outcome_key"),
        UniqueConstraint("owner_id", "request_id", name="test_beneficiary_settlement_request_key"),
        CheckConstraint("status = 'succeeded'", name="test_beneficiary_settlement_status"),
    )

    movement_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid)
    beneficiary_id: Mapped[UUID] = mapped_column(Uuid)
    beneficiary_name: Mapped[str] = mapped_column(String(45))
    request_id: Mapped[UUID | None] = mapped_column(Uuid)
    legacy_outcome_id: Mapped[UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(12), server_default=text("'succeeded'"))
