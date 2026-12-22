"""Store assessment-only Flutterwave accounts and pending payments."""

from alembic import op
import sqlalchemy as sa

revision = "20261213_0010"
down_revision = "20261212_0009"
branch_labels = None
depends_on = None
SCHEMA = "paysplit"


def upgrade():
    op.create_table(
        "flutterwave_salary_accounts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), primary_key=True),
        sa.Column("reference", sa.String(100), nullable=False, unique=True),
        sa.Column("account_number", sa.String(10), nullable=False, unique=True),
        sa.Column("bank_name", sa.String(120), nullable=False),
        sa.Column("account_name", sa.String(160), nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "flutterwave_payments",
        sa.Column("reference", sa.String(100), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("account_number", sa.String(10), nullable=False),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("pay_cycle", sa.Date(), nullable=False),
        sa.Column("checkout_url", sa.String(500)),
        sa.Column("provider_transaction_id", sa.BigInteger(), unique=True),
        sa.Column("credit_id", sa.Uuid(), sa.ForeignKey("paysplit.salary_credits.id"), unique=True),
        sa.UniqueConstraint("owner_id", "pay_cycle", name="flutterwave_payment_owner_cycle"),
        schema=SCHEMA,
    )


def downgrade():
    op.drop_table("flutterwave_payments", schema=SCHEMA)
    op.drop_table("flutterwave_salary_accounts", schema=SCHEMA)
