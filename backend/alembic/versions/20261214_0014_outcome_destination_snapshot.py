"""Save the destination name on new split outcomes without altering immutable history."""

from alembic import op
import sqlalchemy as sa

revision = "20261214_0014"
down_revision = "20261214_0013"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("split_outcomes", sa.Column("destination_name", sa.String(45), nullable=True), schema="paysplit")


def downgrade():
    op.drop_column("split_outcomes", "destination_name", schema="paysplit")
