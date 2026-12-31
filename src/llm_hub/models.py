from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from llm_hub.database import Base


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class Provider(TimestampMixin, Base):
    __tablename__ = "providers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    headquarters: Mapped[str | None] = mapped_column(String(120))
    website_url: Mapped[str] = mapped_column(String(500))
    brand_color: Mapped[str] = mapped_column(String(16), default="#147d64")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    channels: Mapped[list[Channel]] = relationship(back_populates="provider")
    families: Mapped[list[ModelFamily]] = relationship(back_populates="provider")
    sources: Mapped[list[Source]] = relationship(back_populates="provider")


class Channel(TimestampMixin, Base):
    __tablename__ = "channels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    channel_type: Mapped[str] = mapped_column(String(40), default="native")
    base_url: Mapped[str | None] = mapped_column(String(500))

    provider: Mapped[Provider] = relationship(back_populates="channels")
    offerings: Mapped[list[Offering]] = relationship(back_populates="channel")


class ModelFamily(TimestampMixin, Base):
    __tablename__ = "model_families"
    __table_args__ = (UniqueConstraint("provider_id", "slug", name="uq_family_provider_slug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(140), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)

    provider: Mapped[Provider] = relationship(back_populates="families")
    versions: Mapped[list[ModelVersion]] = relationship(back_populates="family")


class ModelVersion(TimestampMixin, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("provider_id", "external_id", name="uq_version_provider_external"),
        Index("ix_versions_release_id", "release_date", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    family_id: Mapped[str] = mapped_column(ForeignKey("model_families.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(240))
    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(240))
    version_name: Mapped[str] = mapped_column(String(240))
    description: Mapped[str | None] = mapped_column(Text)
    summary_zh: Mapped[str | None] = mapped_column(Text)
    release_date: Mapped[date | None] = mapped_column(Date)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lifecycle_status: Mapped[str] = mapped_column(String(24), index=True)
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retirement_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[str | None] = mapped_column(String(240))
    model_type: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    context_window: Mapped[int | None] = mapped_column(Integer)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_parameters: Mapped[int | None] = mapped_column(BigInteger)
    active_parameters: Mapped[int | None] = mapped_column(BigInteger)
    input_modalities: Mapped[list[str] | None] = mapped_column(JSON)
    output_modalities: Mapped[list[str] | None] = mapped_column(JSON)
    weight_access: Mapped[str] = mapped_column(String(24), default="unknown", index=True)
    license_name: Mapped[str | None] = mapped_column(String(160))
    use_cases: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    confidence: Mapped[str] = mapped_column(String(16), default="high")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    provider: Mapped[Provider] = relationship()
    family: Mapped[ModelFamily] = relationship(back_populates="versions")
    offerings: Mapped[list[Offering]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )
    evidence: Mapped[list[FieldEvidence]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )
    alias_bindings: Mapped[list[AliasBinding]] = relationship(
        back_populates="target_model_version", cascade="all, delete-orphan"
    )
    lifecycle_events: Mapped[list[LifecycleEvent]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )
    capabilities: Mapped[list[ModelCapability]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )
    strengths: Mapped[list[ModelStrength]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan", lazy="selectin"
    )
    benchmark_results: Mapped[list[BenchmarkResult]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan", lazy="selectin"
    )


class Offering(TimestampMixin, Base):
    __tablename__ = "offerings"
    __table_args__ = (
        UniqueConstraint("channel_id", "api_model_id", name="uq_offering_channel_identifier"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE")
    )
    channel_id: Mapped[str] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    api_model_id: Mapped[str] = mapped_column(String(240), index=True)
    id_type: Mapped[str] = mapped_column(String(24), default="fixed")
    status: Mapped[str] = mapped_column(String(24), index=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    model_version: Mapped[ModelVersion] = relationship(back_populates="offerings")
    channel: Mapped[Channel] = relationship(back_populates="offerings")
    features: Mapped[list[OfferingFeature]] = relationship(
        back_populates="offering", cascade="all, delete-orphan"
    )
    price_schedules: Mapped[list[OfferingPriceSchedule]] = relationship(
        back_populates="offering", cascade="all, delete-orphan"
    )


class OfferingPriceSchedule(Base):
    __tablename__ = "offering_price_schedules"
    __table_args__ = (
        UniqueConstraint(
            "offering_id",
            "source_id",
            "effective_from",
            name="uq_price_schedule_offering_source_effective",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    offering_id: Mapped[str] = mapped_column(
        ForeignKey("offerings.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    unit_tokens: Mapped[int] = mapped_column(Integer, default=1_000_000)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    offering: Mapped[Offering] = relationship(back_populates="price_schedules")
    source: Mapped[Source] = relationship()
    tiers: Mapped[list[OfferingPriceTier]] = relationship(
        back_populates="schedule",
        cascade="all, delete-orphan",
        order_by="OfferingPriceTier.position",
    )


class OfferingPriceTier(Base):
    __tablename__ = "offering_price_tiers"
    __table_args__ = (
        UniqueConstraint("schedule_id", "position", name="uq_price_tier_schedule_position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    schedule_id: Mapped[str] = mapped_column(
        ForeignKey("offering_price_schedules.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(160), default="default")
    conditions: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    input_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cached_input_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_5m_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    cache_write_1h_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    output_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))

    schedule: Mapped[OfferingPriceSchedule] = relationship(back_populates="tiers")


class ModelCapability(Base):
    __tablename__ = "model_capabilities"
    __table_args__ = (
        UniqueConstraint("model_version_id", "capability_id", name="uq_model_capability"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    capability_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(24))
    basis: Mapped[str] = mapped_column(String(32))
    evidence_url: Mapped[str] = mapped_column(String(1000))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="capabilities")
    source: Mapped[Source] = relationship()


class ModelStrength(Base):
    """An evidence-labelled claim that a model is strong on one dimension."""

    __tablename__ = "model_strengths"
    __table_args__ = (
        UniqueConstraint(
            "model_version_id", "dimension_id", "basis", name="uq_model_strength_basis"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    dimension_id: Mapped[str] = mapped_column(String(64), index=True)
    basis: Mapped[str] = mapped_column(String(32))
    summary_en: Mapped[str] = mapped_column(Text)
    summary_zh: Mapped[str] = mapped_column(Text)
    evidence_url: Mapped[str] = mapped_column(String(1000))
    source_name: Mapped[str] = mapped_column(String(240))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="strengths")


class BenchmarkResult(Base):
    """A published benchmark score, kept verbatim with who reported it."""

    __tablename__ = "benchmark_results"
    __table_args__ = (
        UniqueConstraint(
            "model_version_id", "benchmark_id", "setting", name="uq_benchmark_result_setting"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    benchmark_id: Mapped[str] = mapped_column(String(80), index=True)
    score: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    setting: Mapped[str] = mapped_column(String(80), default="")
    reported_by: Mapped[str] = mapped_column(String(24))
    evidence_url: Mapped[str] = mapped_column(String(1000))
    source_name: Mapped[str] = mapped_column(String(240))
    published_at: Mapped[date | None] = mapped_column(Date)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="benchmark_results")


class OfferingFeature(Base):
    __tablename__ = "offering_features"
    __table_args__ = (
        UniqueConstraint("offering_id", "feature_id", name="uq_offering_feature"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    offering_id: Mapped[str] = mapped_column(
        ForeignKey("offerings.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    feature_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(24))
    basis: Mapped[str] = mapped_column(String(32))
    evidence_url: Mapped[str] = mapped_column(String(1000))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    offering: Mapped[Offering] = relationship(back_populates="features")
    source: Mapped[Source] = relationship()


class AliasBinding(Base):
    __tablename__ = "alias_bindings"
    __table_args__ = (
        UniqueConstraint("channel_id", "alias", "valid_from", name="uq_alias_binding_period"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    channel_id: Mapped[str] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    target_model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE")
    )
    alias: Mapped[str] = mapped_column(String(240), index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    source_url: Mapped[str] = mapped_column(String(1000))

    channel: Mapped[Channel] = relationship()
    target_model_version: Mapped[ModelVersion] = relationship(back_populates="alias_bindings")


class LifecycleEvent(Base):
    __tablename__ = "lifecycle_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(24))
    current_status: Mapped[str] = mapped_column(String(24))
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    source_url: Mapped[str] = mapped_column(String(1000))

    model_version: Mapped[ModelVersion] = relationship(back_populates="lifecycle_events")


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(240))
    source_type: Mapped[str] = mapped_column(String(40))
    url: Mapped[str] = mapped_column(String(1000))
    official_domains: Mapped[list[str]] = mapped_column(JSON, default=list)
    adapter: Mapped[str] = mapped_column(String(120), default="document")
    schedule_minutes: Mapped[int] = mapped_column(Integer, default=360)
    priority: Mapped[int] = mapped_column(Integer, default=50)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    etag: Mapped[str | None] = mapped_column(String(300))
    last_modified: Mapped[str | None] = mapped_column(String(300))

    provider: Mapped[Provider] = relationship(back_populates="sources")
    evidence: Mapped[list[FieldEvidence]] = relationship(back_populates="source")


class FieldEvidence(Base):
    __tablename__ = "field_evidence"
    __table_args__ = (
        UniqueConstraint(
            "model_version_id", "field_name", "source_id", name="uq_evidence_field_source"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE")
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(100))
    raw_value: Mapped[str | None] = mapped_column(Text)
    normalized_value: Mapped[str | None] = mapped_column(Text)
    source_location: Mapped[str | None] = mapped_column(String(500))
    parser_version: Mapped[str] = mapped_column(String(80), default="bootstrap-v1")
    confidence: Mapped[str] = mapped_column(String(16), default="high")
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="evidence")
    source: Mapped[Source] = relationship(back_populates="evidence")


class ChangeEvent(Base):
    __tablename__ = "change_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    entity_type: Mapped[str] = mapped_column(String(60), index=True)
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    field_name: Mapped[str | None] = mapped_column(String(100))
    previous_value: Mapped[dict[str, object] | None] = mapped_column(JSON)
    current_value: Mapped[dict[str, object] | None] = mapped_column(JSON)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    confidence: Mapped[str] = mapped_column(String(16), default="high")


class CollectionRun(Base):
    __tablename__ = "collection_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(30), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    parser_version: Mapped[str | None] = mapped_column(String(80))
    records_seen: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120))
    key_prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    requests_per_minute: Mapped[int] = mapped_column(Integer, default=120)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A key issued for a subscription stops working when the subscription does.
    subscription_id: Mapped[str | None] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), index=True
    )
    subscription: Mapped[Subscription | None] = relationship(back_populates="keys")


class Subscription(TimestampMixin, Base):
    """One year of API and MCP access for one customer. There is a single plan."""

    __tablename__ = "subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), index=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    plan: Mapped[str] = mapped_column(String(20), default="annual")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    keys: Mapped[list[ApiKey]] = relationship(
        back_populates="subscription", cascade="all, delete-orphan"
    )


class ApiUsage(Base):
    """Requests per key per day, so the owner can see who uses the service."""

    __tablename__ = "api_usage"

    key_id: Mapped[str] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)


class CatalogSnapshot(Base):
    """The catalog as last compared, so the service can tell what changed since."""

    __tablename__ = "catalog_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSON)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CatalogEvent(Base):
    """One recorded change to a model: price, status, retirement date, replacement, context."""

    __tablename__ = "catalog_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class Watchlist(TimestampMixin, Base):
    """The models a subscriber uses, and where to send word when something changes for them."""

    __tablename__ = "watchlists"

    subscription_id: Mapped[str] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), primary_key=True
    )
    models: Mapped[list[str]] = mapped_column(JSON, default=list)
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    webhook_secret: Mapped[str | None] = mapped_column(String(64))
    email: Mapped[bool] = mapped_column(Boolean, default=False)
    lang: Mapped[str] = mapped_column(String(2), default="en")
    # What has been told already, so the same news is not sent twice.
    told: Mapped[list[str]] = mapped_column(JSON, default=list)
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

