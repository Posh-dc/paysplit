"""Add HePaid sandbox collection accounts and durable beneficiary payouts."""

from alembic import op
import sqlalchemy as sa

revision = "20261210_0005"
down_revision = "20261209_0004"
branch_labels = None
depends_on = None
SCHEMA = "paysplit"

BASE_OUTCOMES = (
    "requested_kobo >= 0 AND allocated_kobo >= 0 AND ("
    "(status = 'skipped' AND allocated_kobo = 0 AND skip_reason IS NOT NULL AND movement_id IS NULL) OR "
    "(status = 'wallet_posted' AND destination_type = 'wallet' AND allocated_kobo = requested_kobo "
    "AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NOT NULL) OR "
    "(status = 'beneficiary_simulated' AND destination_type = 'beneficiary' AND allocated_kobo = requested_kobo "
    "AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NULL)"
)


def ledger_checks(hepaid: bool) -> None:
    payout = ", 'payout'" if hepaid else ""
    reserve = ", 'payout_reserve'" if hepaid else ""
    queued = (
        " OR (status = 'beneficiary_queued' AND destination_type = 'beneficiary' "
        "AND allocated_kobo = requested_kobo AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NOT NULL)"
        if hepaid else ""
    )
    for table, name, expression in (
        ("ledger_accounts", "ledger_account_kind",
         f"(kind = 'wallet' AND wallet_id IS NOT NULL) OR (kind IN ('salary', 'clearing'{payout}) AND wallet_id IS NULL)"),
        ("ledger_movements", "ledger_movement_kind",
         f"(kind IN ('salary_credit', 'wallet_allocation'{reserve}) AND reversal_of_id IS NULL) OR "
         "(kind = 'reversal' AND reversal_of_id IS NOT NULL AND reversal_of_id <> id)"),
        ("split_outcomes", "split_outcome_amounts", BASE_OUTCOMES + queued + ")"),
    ):
        op.drop_constraint(name, table, type_="check", schema=SCHEMA)
        op.create_check_constraint(name, table, expression, schema=SCHEMA)


def upgrade() -> None:
    op.add_column("beneficiaries", sa.Column("payout_destination", sa.LargeBinary()), schema=SCHEMA)
    op.create_table(
        "hepaid_salary_accounts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), primary_key=True),
        sa.Column("provider_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False, unique=True),
        sa.Column("account_number", sa.String(10), nullable=False, unique=True),
        sa.Column("bank_name", sa.String(120), nullable=False),
        sa.Column("account_name", sa.String(160), nullable=False),
        sa.CheckConstraint("account_number ~ '^[0-9]{10}$'", name="hepaid_salary_account_number_format"),
        schema=SCHEMA,
    )
    op.create_unique_constraint("split_outcome_owner_id_key", "split_outcomes", ["owner_id", "id"], schema=SCHEMA)
    op.create_table(
        "beneficiary_payouts",
        sa.Column("outcome_id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("destination", sa.LargeBinary(), nullable=False),
        sa.Column("provider_id", sa.Uuid(), unique=True),
        sa.Column("status", sa.String(12), server_default="queued", nullable=False),
        sa.ForeignKeyConstraint(["owner_id", "outcome_id"], ["paysplit.split_outcomes.owner_id", "paysplit.split_outcomes.id"]),
        sa.CheckConstraint("status IN ('queued', 'pending', 'succeeded', 'failed', 'reversed')", name="beneficiary_payout_status"),
        schema=SCHEMA,
    )
    ledger_checks(True)
    op.execute("""
        CREATE FUNCTION paysplit.validate_payout_accounts() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
            IF NEW.kind = 'payout_reserve' AND (
                (SELECT kind FROM paysplit.ledger_accounts WHERE id = NEW.debit_account_id) IS DISTINCT FROM 'salary'
                OR (SELECT kind FROM paysplit.ledger_accounts WHERE id = NEW.credit_account_id) IS DISTINCT FROM 'payout'
            ) THEN
                RAISE EXCEPTION 'Invalid payout reserve accounts' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER validate_payout_accounts BEFORE INSERT ON paysplit.ledger_movements "
               "FOR EACH ROW EXECUTE FUNCTION paysplit.validate_payout_accounts()")


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM paysplit.beneficiary_payouts)
               OR EXISTS (SELECT 1 FROM paysplit.hepaid_salary_accounts)
               OR EXISTS (SELECT 1 FROM paysplit.beneficiaries WHERE payout_destination IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot remove stored HePaid accounts, recipients, or payout records';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER validate_payout_accounts ON paysplit.ledger_movements")
    op.execute("DROP FUNCTION paysplit.validate_payout_accounts()")
    ledger_checks(False)
    op.drop_table("beneficiary_payouts", schema=SCHEMA)
    op.drop_constraint("split_outcome_owner_id_key", "split_outcomes", type_="unique", schema=SCHEMA)
    op.drop_table("hepaid_salary_accounts", schema=SCHEMA)
    op.drop_column("beneficiaries", "payout_destination", schema=SCHEMA)
