"""Persist direct Monnify sandbox reserved accounts."""

import sqlalchemy as sa
from alembic import op

revision = "20261212_0009"
down_revision = "20261211_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monnify_salary_accounts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), primary_key=True),
        sa.Column("reference", sa.String(100), nullable=False, unique=True),
        sa.Column("account_number", sa.String(10), nullable=False, unique=True),
        sa.Column("bank_name", sa.String(120), nullable=False),
        sa.Column("account_name", sa.String(160), nullable=False),
        sa.CheckConstraint("account_number ~ '^[0-9]{10}$'", name="monnify_salary_account_number_format"),
        schema="paysplit",
    )


def downgrade() -> None:
    op.drop_table("monnify_salary_accounts", schema="paysplit")
