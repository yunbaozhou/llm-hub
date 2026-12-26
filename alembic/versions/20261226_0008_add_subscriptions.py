"""Annual subscriptions: keys that expire with them, and requests counted per day."""

import sqlalchemy as sa

from alembic import op

revision = "20261226_0008"
down_revision = "20261224_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "subscriptions" not in tables:
        op.create_table(
            "subscriptions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("email", sa.String(length=254), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("plan", sa.String(length=20), nullable=False, server_default="annual"),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_subscriptions_email", "subscriptions", ["email"])
        op.create_index("ix_subscriptions_expires_at", "subscriptions", ["expires_at"])
    columns = {column["name"] for column in inspector.get_columns("api_keys")}
    if "subscription_id" not in columns:
        with op.batch_alter_table("api_keys") as batch_op:
            batch_op.add_column(sa.Column("subscription_id", sa.String(length=36), nullable=True))
            batch_op.create_index("ix_api_keys_subscription_id", ["subscription_id"])
            batch_op.create_foreign_key(
                "fk_api_keys_subscription_id",
                "subscriptions",
                ["subscription_id"],
                ["id"],
                ondelete="CASCADE",
            )
    if "api_usage" not in tables:
        op.create_table(
            "api_usage",
            sa.Column(
                "key_id",
                sa.String(length=36),
                sa.ForeignKey("api_keys.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("day", sa.Date(), primary_key=True),
            sa.Column("requests", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    op.drop_table("api_usage")
    # SQLite rebuilds the table and does not keep the constraint's name.
    named = op.get_bind().dialect.name != "sqlite"
    with op.batch_alter_table("api_keys") as batch_op:
        if named:
            batch_op.drop_constraint("fk_api_keys_subscription_id", type_="foreignkey")
        batch_op.drop_index("ix_api_keys_subscription_id")
        batch_op.drop_column("subscription_id")
    op.drop_table("subscriptions")
