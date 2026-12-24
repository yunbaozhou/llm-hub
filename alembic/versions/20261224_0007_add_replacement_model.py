"""Record the replacement a provider names when it deprecates a model."""

import sqlalchemy as sa

from alembic import op

revision = "20261224_0007"
down_revision = "20261224_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("model_versions")}
    if "replaced_by" not in columns:
        with op.batch_alter_table("model_versions") as batch_op:
            batch_op.add_column(sa.Column("replaced_by", sa.String(length=240), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("model_versions") as batch_op:
        batch_op.drop_column("replaced_by")
