"""Add an optional description to existing wallets."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0021"
down_revision = "20261215_0020"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("wallets", sa.Column("description", sa.String(240)), schema="paysplit")


def downgrade():
    op.drop_column("wallets", "description", schema="paysplit")
