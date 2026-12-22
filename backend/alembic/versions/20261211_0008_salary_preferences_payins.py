"""Store expected salary planning preferences and admin test pay-in attribution."""

import sqlalchemy as sa
from alembic import op

revision = "20261211_0008"
down_revision = "20261211_0007"
branch_labels = None
depends_on = None
SCHEMA = "paysplit"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("expected_salary_kobo", sa.BigInteger()), schema=SCHEMA)
    op.create_check_constraint(
        "profile_expected_salary_range", "profiles",
        "expected_salary_kobo BETWEEN 1 AND 100000000000", schema=SCHEMA,
    )
    op.add_column("salary_credits", sa.Column("recorded_by", sa.Uuid()), schema=SCHEMA)
    op.drop_constraint("admin_audit_event_action", "admin_audit_events", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "admin_audit_event_action", "admin_audit_events",
        "action IN ('admin_access_granted', 'admin_access_denied', 'admin_profile_updated', "
        "'salary_payin_recorded')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("admin_audit_event_action", "admin_audit_events", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "admin_audit_event_action", "admin_audit_events",
        "action IN ('admin_access_granted', 'admin_access_denied', 'admin_profile_updated')",
        schema=SCHEMA,
    )
    op.drop_column("salary_credits", "recorded_by", schema=SCHEMA)
    op.drop_constraint("profile_expected_salary_range", "profiles", schema=SCHEMA, type_="check")
    op.drop_column("profiles", "expected_salary_kobo", schema=SCHEMA)
