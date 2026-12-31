"""The service's own change history, and subscribers' watchlists."""

import sqlalchemy as sa

from alembic import op

revision = "20261231_0009"
down_revision = "20261226_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "catalog_snapshots" not in tables:
        op.create_table(
            "catalog_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("document", sa.JSON(), nullable=False),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "catalog_events" not in tables:
        op.create_table(
            "catalog_events",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("date", sa.String(length=10), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
        )
        op.create_index("ix_catalog_events_date", "catalog_events", ["date"])
    if "watchlists" not in tables:
        op.create_table(
            "watchlists",
            sa.Column(
                "subscription_id",
                sa.String(length=36),
                sa.ForeignKey("subscriptions.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("models", sa.JSON(), nullable=False),
            sa.Column("webhook_url", sa.String(length=500), nullable=True),
            sa.Column("webhook_secret", sa.String(length=64), nullable=True),
            sa.Column("email", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("lang", sa.String(length=2), nullable=False, server_default="en"),
            sa.Column("told", sa.JSON(), nullable=False),
            sa.Column("last_notified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("watchlists")
    op.drop_table("catalog_events")
    op.drop_table("catalog_snapshots")
