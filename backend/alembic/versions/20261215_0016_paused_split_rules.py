"""Distinguish a paused rule from a draft."""

from alembic import op

revision = "20261215_0016"
down_revision = "20261215_0015"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("split_rule_status", "split_rules", schema="paysplit", type_="check")
    op.create_check_constraint("split_rule_status", "split_rules",
                               "status IN ('draft', 'active', 'paused')", schema="paysplit")


def downgrade():
    op.execute("UPDATE paysplit.split_rules SET status = 'draft' WHERE status = 'paused'")
    op.drop_constraint("split_rule_status", "split_rules", schema="paysplit", type_="check")
    op.create_check_constraint("split_rule_status", "split_rules",
                               "status IN ('draft', 'active')", schema="paysplit")
