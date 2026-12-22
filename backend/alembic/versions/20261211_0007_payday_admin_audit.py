"""Store expected payday, admin profiles and admin audit events."""

import sqlalchemy as sa
from alembic import op

revision = "20261211_0007"
down_revision = "20261211_0006"
branch_labels = None
depends_on = None
SCHEMA = "paysplit"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("expected_payday", sa.SmallInteger()), schema=SCHEMA)
    op.create_check_constraint("profile_expected_payday_range", "profiles",
                               "expected_payday BETWEEN 1 AND 31", schema=SCHEMA)
    op.create_table(
        "admin_profiles",
        sa.Column("actor_id", sa.Uuid(), primary_key=True),
        sa.Column("first_name", sa.String(45), nullable=False),
        sa.Column("last_name", sa.String(45), nullable=False),
        sa.Column("phone", sa.String(16)),
        schema=SCHEMA,
    )
    op.create_table(
        "admin_audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "action IN ('admin_access_granted', 'admin_access_denied', 'admin_profile_updated')",
            name="admin_audit_event_action",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_paysplit_admin_audit_events_actor_id", "admin_audit_events", ["actor_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("admin_audit_events", schema=SCHEMA)
    op.drop_table("admin_profiles", schema=SCHEMA)
    op.drop_column("profiles", "expected_payday", schema=SCHEMA)
