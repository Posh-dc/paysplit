"""Link one Test Mode settlement to each reconciled historical outcome."""

from alembic import op
import sqlalchemy as sa

revision = "20261215_0020"
down_revision = "20261215_0019"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("test_beneficiary_settlements", schema="paysplit") as table:
        table.add_column(sa.Column("legacy_outcome_id", sa.Uuid(), nullable=True))
        table.create_foreign_key(
            "test_beneficiary_settlement_outcome_fk", "split_outcomes",
            ["owner_id", "legacy_outcome_id"], ["owner_id", "id"], referent_schema="paysplit",
        )
        table.create_unique_constraint("test_beneficiary_settlement_outcome_key", ["legacy_outcome_id"])


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM paysplit.test_beneficiary_settlements WHERE legacy_outcome_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot remove links to posted historical settlements';
            END IF;
        END $$
    """)
    with op.batch_alter_table("test_beneficiary_settlements", schema="paysplit") as table:
        table.drop_constraint("test_beneficiary_settlement_outcome_key", type_="unique")
        table.drop_constraint("test_beneficiary_settlement_outcome_fk", type_="foreignkey")
        table.drop_column("legacy_outcome_id")
