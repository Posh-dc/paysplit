"""Store shared Flutterwave Test Mode setup independently of dedicated accounts."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0017"
down_revision = "20261215_0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("profiles", sa.Column("shared_salary_setup_completed", sa.Boolean(),
                                       nullable=False, server_default=sa.false()), schema="paysplit")


def downgrade():
    op.drop_column("profiles", "shared_salary_setup_completed", schema="paysplit")
