"""Add beneficiaries and owner-scoped draft split rules."""

from alembic import op
import sqlalchemy as sa

revision = "20261209_0002"
down_revision = "20261209_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("wallet_owner_id_key", "wallets", ["owner_id", "id"], schema="paysplit")
    op.create_table(
        "beneficiaries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("name", sa.String(45), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("bank_name", sa.String(60), nullable=False),
        sa.Column("account_last_four", sa.String(4), nullable=False),
        sa.Column("narration", sa.String(80)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("owner_id", "id", name="beneficiary_owner_id_key"),
        sa.CheckConstraint("account_last_four ~ '^[0-9]{4}$'", name="beneficiary_last_four"),
        schema="paysplit",
    )
    op.create_table(
        "split_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("name", sa.String(45), nullable=False),
        sa.Column("wallet_id", sa.Uuid()),
        sa.Column("beneficiary_id", sa.Uuid()),
        sa.Column("priority", sa.SmallInteger(), nullable=False),
        sa.Column("fixed_kobo", sa.BigInteger()),
        sa.Column("percentage_bps", sa.SmallInteger()),
        sa.Column("status", sa.String(12), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("creation_order", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "wallet_id"], ["paysplit.wallets.owner_id", "paysplit.wallets.id"],
            name="split_rule_owned_wallet_fk",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "beneficiary_id"], ["paysplit.beneficiaries.owner_id", "paysplit.beneficiaries.id"],
            name="split_rule_owned_beneficiary_fk",
        ),
        sa.UniqueConstraint("wallet_id", name="split_rule_one_per_wallet"),
        sa.UniqueConstraint("beneficiary_id", name="split_rule_one_per_beneficiary"),
        sa.CheckConstraint("(wallet_id IS NULL) <> (beneficiary_id IS NULL)", name="split_rule_one_destination"),
        sa.CheckConstraint("priority BETWEEN 1 AND 10", name="split_rule_priority"),
        sa.CheckConstraint(
            "(fixed_kobo IS NOT NULL AND fixed_kobo BETWEEN 1 AND 100000000000 AND percentage_bps IS NULL) OR "
            "(fixed_kobo IS NULL AND percentage_bps IS NOT NULL AND percentage_bps BETWEEN 1 AND 10000)",
            name="split_rule_one_allocation",
        ),
        sa.CheckConstraint("status = 'draft'", name="split_rule_draft_only"),
        schema="paysplit",
    )
    op.create_index("ix_paysplit_split_rules_owner_id", "split_rules", ["owner_id"], schema="paysplit")


def downgrade() -> None:
    op.drop_table("split_rules", schema="paysplit")
    op.drop_table("beneficiaries", schema="paysplit")
    op.drop_constraint("wallet_owner_id_key", "wallets", schema="paysplit", type_="unique")
