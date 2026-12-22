"""Persist optional in-app split alert preference."""

from alembic import op
import sqlalchemy as sa

revision = "20261214_0013"
down_revision = "20261214_0012"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("profiles", sa.Column("split_alerts_enabled", sa.Boolean(), nullable=False, server_default=sa.true()), schema="paysplit")


def downgrade():
    op.drop_column("profiles", "split_alerts_enabled", schema="paysplit")
