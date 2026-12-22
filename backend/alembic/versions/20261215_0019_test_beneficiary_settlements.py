"""Persist balanced Test Mode beneficiary settlements and direct request keys."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0019"
down_revision = "20261215_0018"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "test_beneficiary_settlements",
        sa.Column("movement_id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("beneficiary_id", sa.Uuid(), nullable=False),
        sa.Column("beneficiary_name", sa.String(45), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="succeeded"),
        sa.ForeignKeyConstraint(
            ["owner_id", "movement_id"], ["paysplit.ledger_movements.owner_id", "paysplit.ledger_movements.id"],
        ),
        sa.UniqueConstraint("owner_id", "request_id", name="test_beneficiary_settlement_request_key"),
        sa.CheckConstraint("status = 'succeeded'", name="test_beneficiary_settlement_status"),
        schema="paysplit",
    )
    op.execute("""
        CREATE TRIGGER test_beneficiary_settlements_immutable
        BEFORE UPDATE OR DELETE ON paysplit.test_beneficiary_settlements
        FOR EACH ROW EXECUTE FUNCTION paysplit.prevent_ledger_mutation()
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM paysplit.test_beneficiary_settlements) THEN
                RAISE EXCEPTION 'Cannot remove posted Test Mode beneficiary settlements';
            END IF;
        END $$
    """)
    op.drop_table("test_beneficiary_settlements", schema="paysplit")
