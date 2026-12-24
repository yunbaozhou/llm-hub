"""Add model parameter counts and offering price history."""

import sqlalchemy as sa

from alembic import op

revision = "20261020_0005"
down_revision = "20261020_0004"
branch_labels = None
depends_on = None

PROVIDER_DESCRIPTION_CHANGES = {
    "anthropic": (
        "以 Claude 系列为核心，专注安全、可靠的通用推理与复杂知识工作。",
        "成立于 2021 年的 AI 安全公司，由前 OpenAI 研究人员创办，研发 Claude 系列模型。",
    ),
    "deepseek": (
        "专注通用与推理模型研发，通过开放模型和 API 服务支持开发者生态。",
        "中国 AI 研究机构，以高效、开放权重模型和较低推理成本受到关注。",
    ),
    "google": (
        "以 Gemini 系列连接多模态基础模型、开发平台和 Google 产品生态。",
        "Google DeepMind 研发 Gemini 系列，将多模态基础模型连接到开发平台和 Google 产品生态。",
    ),
    "mistral-ai": (
        "欧洲基础模型公司，提供开放权重模型、商用模型与企业部署方案。",
        "成立于 2023 年的法国 AI 公司，提供开放权重模型、商用模型与企业部署方案。",
    ),
    "moonshot-ai": (
        "以 Kimi 为核心研发长上下文与推理模型，并通过开放平台提供模型服务。",
        "中国 AI 公司，以 Kimi 为核心研发长上下文和混合专家模型，并提供开放平台服务。",
    ),
    "nvidia": (
        "围绕 Nemotron 等模型构建生成式 AI 研发、推理与加速计算平台。",
        "围绕 Nemotron 等模型开放权重、训练数据集与训练方案，并提供生成式 AI 加速平台。",
    ),
    "openai": (
        "以 GPT 和 o 系列为核心，提供通用、多模态与推理模型及开发平台。",
        "ChatGPT 与 GPT 系列的开发者，专注大规模语言模型，并提供通用、多模态与推理模型平台。",
    ),
}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    model_columns = {
        column["name"] for column in inspector.get_columns("model_versions")
    }
    with op.batch_alter_table("model_versions") as batch_op:
        if "total_parameters" not in model_columns:
            batch_op.add_column(sa.Column("total_parameters", sa.BigInteger(), nullable=True))
        if "active_parameters" not in model_columns:
            batch_op.add_column(sa.Column("active_parameters", sa.BigInteger(), nullable=True))

    inspector = sa.inspect(bind)
    if not inspector.has_table("offering_price_schedules"):
        op.create_table(
            "offering_price_schedules",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("offering_id", sa.String(length=36), nullable=False),
            sa.Column("source_id", sa.String(length=36), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="USD"),
            sa.Column("unit_tokens", sa.Integer(), nullable=False, server_default="1000000"),
            sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
            sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["offering_id"], ["offerings.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "offering_id",
                "source_id",
                "effective_from",
                name="uq_price_schedule_offering_source_effective",
            ),
        )
        op.create_index(
            "ix_offering_price_schedules_offering_id",
            "offering_price_schedules",
            ["offering_id"],
        )

    inspector = sa.inspect(bind)
    if not inspector.has_table("offering_price_tiers"):
        op.create_table(
            "offering_price_tiers",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("schedule_id", sa.String(length=36), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("name", sa.String(length=160), nullable=False, server_default="default"),
            sa.Column("conditions", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("input_rate", sa.Numeric(20, 8), nullable=True),
            sa.Column("cached_input_rate", sa.Numeric(20, 8), nullable=True),
            sa.Column("cache_write_rate", sa.Numeric(20, 8), nullable=True),
            sa.Column("cache_write_5m_rate", sa.Numeric(20, 8), nullable=True),
            sa.Column("cache_write_1h_rate", sa.Numeric(20, 8), nullable=True),
            sa.Column("output_rate", sa.Numeric(20, 8), nullable=True),
            sa.ForeignKeyConstraint(
                ["schedule_id"], ["offering_price_schedules.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "schedule_id", "position", name="uq_price_tier_schedule_position"
            ),
        )
        op.create_index(
            "ix_offering_price_tiers_schedule_id",
            "offering_price_tiers",
            ["schedule_id"],
        )

    _replace_managed_provider_descriptions(bind, use_new=True)


def downgrade() -> None:
    bind = op.get_bind()
    _replace_managed_provider_descriptions(bind, use_new=False)
    inspector = sa.inspect(bind)
    if inspector.has_table("offering_price_tiers"):
        op.drop_index(
            "ix_offering_price_tiers_schedule_id", table_name="offering_price_tiers"
        )
        op.drop_table("offering_price_tiers")
    inspector = sa.inspect(bind)
    if inspector.has_table("offering_price_schedules"):
        op.drop_index(
            "ix_offering_price_schedules_offering_id",
            table_name="offering_price_schedules",
        )
        op.drop_table("offering_price_schedules")

    columns = {
        column["name"] for column in sa.inspect(bind).get_columns("model_versions")
    }
    with op.batch_alter_table("model_versions") as batch_op:
        if "active_parameters" in columns:
            batch_op.drop_column("active_parameters")
        if "total_parameters" in columns:
            batch_op.drop_column("total_parameters")


def _replace_managed_provider_descriptions(
    bind: sa.engine.Connection, *, use_new: bool
) -> None:
    providers = sa.table(
        "providers",
        sa.column("slug", sa.String()),
        sa.column("description", sa.Text()),
    )
    for slug, (old_description, new_description) in PROVIDER_DESCRIPTION_CHANGES.items():
        expected = new_description if use_new else old_description
        previous = old_description if use_new else new_description
        bind.execute(
            providers.update()
            .where(providers.c.slug == slug)
            .where(
                sa.or_(
                    providers.c.description.is_(None),
                    providers.c.description == previous,
                )
            )
            .values(description=expected)
        )
