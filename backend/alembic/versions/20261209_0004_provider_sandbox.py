"""Store Dojah attempt statuses and Paystack test salary account mappings."""

from alembic import op
import sqlalchemy as sa

revision = "20261209_0004"
down_revision = "20261209_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "identity_attempts",
        sa.Column("reference", sa.String(40), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("widget_id", sa.String(100), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'verified', 'rejected')", name="identity_attempt_status"),
        schema="paysplit",
    )
    op.create_index("ix_paysplit_identity_attempts_owner_id", "identity_attempts", ["owner_id"], schema="paysplit")
    op.create_table(
        "salary_accounts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), primary_key=True),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("provider_id", sa.String(30), unique=True),
        sa.Column("customer_code", sa.String(80), unique=True),
        sa.Column("account_number", sa.String(10), unique=True),
        sa.Column("bank_name", sa.String(120)),
        sa.Column("account_name", sa.String(160)),
        sa.CheckConstraint(
            "(status = 'failed' AND provider_id IS NULL AND customer_code IS NULL AND account_number IS NULL "
            "AND bank_name IS NULL AND account_name IS NULL) OR "
            "(status = 'ready' AND provider_id IS NOT NULL AND customer_code IS NOT NULL "
            "AND account_number IS NOT NULL AND bank_name IS NOT NULL AND account_name IS NOT NULL)",
            name="salary_account_status_details",
        ),
        sa.CheckConstraint("account_number ~ '^[0-9]{10}$'", name="salary_account_number_format"),
        schema="paysplit",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM paysplit.identity_attempts)
             OR EXISTS (SELECT 1 FROM paysplit.salary_accounts) THEN
            RAISE EXCEPTION 'Provider records exist; retain their audit and ownership mappings';
          END IF;
        END $$;
    """)
    op.drop_table("salary_accounts", schema="paysplit")
    op.drop_table("identity_attempts", schema="paysplit")
