"""Add durable Flutterwave provisioning and distinguish test and live records."""

from alembic import op
import sqlalchemy as sa

revision = "20261213_0011"
down_revision = "20261213_0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("flutterwave_salary_accounts", sa.Column("provider_reference", sa.String(100)), schema="paysplit")
    for table in ("flutterwave_salary_accounts", "flutterwave_payments"):
        op.add_column(table, sa.Column("test_mode", sa.Boolean(), nullable=False, server_default=sa.true()), schema="paysplit")
    op.create_table(
        "flutterwave_provisions",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), primary_key=True),
        sa.Column("test_mode", sa.Boolean(), primary_key=True),
        sa.Column("reference", sa.String(100), nullable=False, unique=True),
        sa.Column("dispatched", sa.Boolean(), nullable=False),
        sa.Column("provider_reference", sa.String(100)),
        sa.Column("identity_digest", sa.String(64)),
        schema="paysplit",
    )


def downgrade():
    op.drop_table("flutterwave_provisions", schema="paysplit")
    for table in ("flutterwave_salary_accounts", "flutterwave_payments"):
        op.drop_column(table, "test_mode", schema="paysplit")
    op.drop_column("flutterwave_salary_accounts", "provider_reference", schema="paysplit")
