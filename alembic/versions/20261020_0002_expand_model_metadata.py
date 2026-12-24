"""Add normalized model metadata fields to legacy catalogs."""

from collections.abc import Iterable

import sqlalchemy as sa

from alembic import op

revision = "20261020_0002"
down_revision = "20261018_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("model_versions")}

    additions = {
        "model_type": sa.Column(
            "model_type", sa.String(length=32), nullable=False, server_default="unknown"
        ),
        "max_output_tokens": sa.Column("max_output_tokens", sa.Integer(), nullable=True),
        "input_modalities": sa.Column("input_modalities", sa.JSON(), nullable=True),
        "output_modalities": sa.Column("output_modalities", sa.JSON(), nullable=True),
        "weight_access": sa.Column(
            "weight_access", sa.String(length=24), nullable=False, server_default="unknown"
        ),
        "license_name": sa.Column("license_name", sa.String(length=160), nullable=True),
    }
    for name, column in additions.items():
        if name not in columns:
            op.add_column("model_versions", column)

    columns = {column["name"] for column in sa.inspect(bind).get_columns("model_versions")}
    if "modalities" in columns:
        bind.execute(
            sa.text(
                "UPDATE model_versions "
                "SET input_modalities = modalities "
                "WHERE input_modalities IS NULL"
            )
        )
    bind.execute(
        sa.text(
            "UPDATE model_versions "
            "SET output_modalities = :modalities "
            "WHERE output_modalities IS NULL"
        ),
        {"modalities": '["text"]'},
    )
    bind.execute(
        sa.text("UPDATE model_versions SET model_type = 'generative' WHERE model_type = 'unknown'")
    )
    if "capabilities" in columns:
        bind.execute(
            sa.text(
                "UPDATE model_versions "
                "SET weight_access = 'open' "
                "WHERE capabilities LIKE '%open_weights%'"
            )
        )

    index_names = {index["name"] for index in sa.inspect(bind).get_indexes("model_versions")}
    _create_missing_indexes(index_names)


def _create_missing_indexes(index_names: Iterable[str]) -> None:
    if "ix_model_versions_model_type" not in index_names:
        op.create_index(
            "ix_model_versions_model_type", "model_versions", ["model_type"], unique=False
        )
    if "ix_model_versions_weight_access" not in index_names:
        op.create_index(
            "ix_model_versions_weight_access",
            "model_versions",
            ["weight_access"],
            unique=False,
        )


def downgrade() -> None:
    # The legacy columns remain available, but dropping normalized metadata would lose
    # facts collected after this migration. Preserve the additive compatibility change.
    pass
