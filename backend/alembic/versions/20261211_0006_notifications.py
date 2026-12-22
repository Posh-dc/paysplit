"""Store split and payout notifications and their email delivery state."""

import sqlalchemy as sa
from alembic import op

revision = "20261211_0006"
down_revision = "20261210_0005"
branch_labels = None
depends_on = None
SCHEMA = "paysplit"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("notification_email", sa.String(254)), schema=SCHEMA)
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("paysplit.profiles.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("message", sa.String(240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("email_sent_at", sa.DateTime(timezone=True)),
        sa.Column("email_retry_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("kind", "source_id", name="notification_event_key"),
        schema=SCHEMA,
    )
    op.create_index("ix_paysplit_notifications_owner_id", "notifications", ["owner_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("notifications", schema=SCHEMA)
    op.drop_column("profiles", "notification_email", schema=SCHEMA)
