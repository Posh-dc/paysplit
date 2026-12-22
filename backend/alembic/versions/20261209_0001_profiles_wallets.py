"""Create owner profiles and NGN wallets."""

from alembic import op
import sqlalchemy as sa

revision = "20261209_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("paysplit"))
    op.create_table(
        "profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="paysplit",
    )
    op.create_table(
        "wallets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("name", sa.String(45), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("target_kobo", sa.BigInteger(), nullable=True),
        sa.Column("balance_kobo", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("currency", sa.String(3), server_default=sa.text("'NGN'"), nullable=False),
        sa.Column("color", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 45", name="wallet_name_length"),
        sa.CheckConstraint("currency = 'NGN'", name="wallet_currency"),
        sa.CheckConstraint("balance_kobo >= 0", name="wallet_nonnegative_balance"),
        sa.CheckConstraint("target_kobo BETWEEN 1 AND 100000000000", name="wallet_target_range"),
        schema="paysplit",
    )
    op.create_index("ix_paysplit_wallets_owner_id", "wallets", ["owner_id"], schema="paysplit")


def downgrade() -> None:
    op.drop_table("wallets", schema="paysplit")
    op.drop_table("profiles", schema="paysplit")
    op.execute(sa.schema.DropSchema("paysplit"))
