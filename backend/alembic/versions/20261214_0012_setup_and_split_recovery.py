"""Persist setup completion and recoverable Flutterwave split failures."""

from alembic import op
import sqlalchemy as sa

revision = "20261214_0012"
down_revision = "20261213_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("profiles", sa.Column("setup_completed", sa.Boolean(), nullable=False, server_default=sa.false()), schema="paysplit")
    op.add_column("flutterwave_payments", sa.Column("split_error", sa.String(250)), schema="paysplit")


def downgrade():
    op.drop_column("flutterwave_payments", "split_error", schema="paysplit")
    op.drop_column("profiles", "setup_completed", schema="paysplit")
