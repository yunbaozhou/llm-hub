"""Add evidence-labelled model strengths, benchmark results and a Chinese summary."""

import sqlalchemy as sa

from alembic import op

revision = "20261224_0006"
down_revision = "20261020_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("model_versions")}
    if "summary_zh" not in columns:
        with op.batch_alter_table("model_versions") as batch_op:
            batch_op.add_column(sa.Column("summary_zh", sa.Text(), nullable=True))

    if not inspector.has_table("model_strengths"):
        op.create_table(
            "model_strengths",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("model_version_id", sa.String(length=36), nullable=False),
            sa.Column("dimension_id", sa.String(length=64), nullable=False),
            sa.Column("basis", sa.String(length=32), nullable=False),
            sa.Column("summary_en", sa.Text(), nullable=False),
            sa.Column("summary_zh", sa.Text(), nullable=False),
            sa.Column("evidence_url", sa.String(length=1000), nullable=False),
            sa.Column("source_name", sa.String(length=240), nullable=False),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["model_version_id"], ["model_versions.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "model_version_id", "dimension_id", "basis", name="uq_model_strength_basis"
            ),
        )
        op.create_index(
            "ix_model_strengths_model_version_id", "model_strengths", ["model_version_id"]
        )
        op.create_index("ix_model_strengths_dimension_id", "model_strengths", ["dimension_id"])

    if not inspector.has_table("benchmark_results"):
        op.create_table(
            "benchmark_results",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("model_version_id", sa.String(length=36), nullable=False),
            sa.Column("benchmark_id", sa.String(length=80), nullable=False),
            sa.Column("score", sa.Numeric(12, 4), nullable=False),
            sa.Column("setting", sa.String(length=80), nullable=False),
            sa.Column("reported_by", sa.String(length=24), nullable=False),
            sa.Column("evidence_url", sa.String(length=1000), nullable=False),
            sa.Column("source_name", sa.String(length=240), nullable=False),
            sa.Column("published_at", sa.Date(), nullable=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["model_version_id"], ["model_versions.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "model_version_id", "benchmark_id", "setting", name="uq_benchmark_result_setting"
            ),
        )
        op.create_index(
            "ix_benchmark_results_model_version_id", "benchmark_results", ["model_version_id"]
        )
        op.create_index("ix_benchmark_results_benchmark_id", "benchmark_results", ["benchmark_id"])


def downgrade() -> None:
    op.drop_table("benchmark_results")
    op.drop_table("model_strengths")
    with op.batch_alter_table("model_versions") as batch_op:
        batch_op.drop_column("summary_zh")
