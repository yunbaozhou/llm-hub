"""Add an independent publication state for model versions."""

import sqlalchemy as sa

from alembic import op

revision = "20261020_0004"
down_revision = "20261020_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("model_versions")}
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("model_versions")}
    with op.batch_alter_table("model_versions") as batch_op:
        if "is_active" not in columns:
            batch_op.add_column(
                sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true())
            )
        if "ix_model_versions_is_active" not in indexes:
            batch_op.create_index("ix_model_versions_is_active", ["is_active"])


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("model_versions")}
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("model_versions")}
    with op.batch_alter_table("model_versions") as batch_op:
        if "ix_model_versions_is_active" in indexes:
            batch_op.drop_index("ix_model_versions_is_active")
        if "is_active" in columns:
            batch_op.drop_column("is_active")
