"""Allow current writers to coexist with legacy model metadata columns."""

import sqlalchemy as sa

from alembic import op

revision = "20261020_0003"
down_revision = "20261020_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {
        column["name"]: column
        for column in sa.inspect(bind).get_columns("model_versions")
    }
    legacy_columns = [
        name
        for name in ("modalities", "capabilities")
        if name in columns and not columns[name]["nullable"]
    ]
    if not legacy_columns:
        return

    with op.batch_alter_table("model_versions") as batch_op:
        for name in legacy_columns:
            batch_op.alter_column(name, existing_type=sa.JSON(), nullable=True)


def downgrade() -> None:
    # Existing deployments may contain rows created by the normalized schema. Making
    # legacy columns required again would invalidate those rows, so keep this additive.
    pass
