"""Store the provider-backed shared Test Mode collection separately from dedicated accounts."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0018"
down_revision = "20261215_0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "flutterwave_test_collection",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("reference", sa.String(100), nullable=False),
        sa.Column("dispatched", sa.Boolean(), nullable=False),
        sa.Column("provider_reference", sa.String(100), nullable=True),
        sa.Column("account_number", sa.String(10), nullable=True),
        sa.Column("bank_name", sa.String(120), nullable=True),
        sa.CheckConstraint("id = 1", name="flutterwave_test_collection_singleton"),
        sa.CheckConstraint("account_number ~ '^[0-9]{10}$'", name="flutterwave_test_collection_number_format"),
        schema="paysplit",
    )


def downgrade():
    op.drop_table("flutterwave_test_collection", schema="paysplit")
