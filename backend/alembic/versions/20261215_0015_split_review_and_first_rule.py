"""Record first-rule completion and available funds at execution."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0015"
down_revision = "20261214_0014"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("profiles", sa.Column("first_rule_created", sa.Boolean(), nullable=False,
                                       server_default=sa.false()), schema="paysplit")
    op.execute("""
        UPDATE paysplit.profiles AS profile SET first_rule_created = TRUE
        WHERE EXISTS (SELECT 1 FROM paysplit.split_rules WHERE owner_id = profile.id)
           OR EXISTS (SELECT 1 FROM paysplit.split_outcomes WHERE owner_id = profile.id)
    """)
    op.add_column("split_outcomes", sa.Column("available_kobo", sa.BigInteger(), nullable=True), schema="paysplit")


def downgrade():
    op.drop_column("split_outcomes", "available_kobo", schema="paysplit")
    op.drop_column("profiles", "first_rule_created", schema="paysplit")
