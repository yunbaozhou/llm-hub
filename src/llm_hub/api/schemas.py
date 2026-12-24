from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PageMeta(ApiModel):
    next_cursor: str | None
    limit: int
    has_more: bool


class ProviderSummary(ApiModel):
    id: str
    slug: str
    name: str
    logo_url: str


class ProviderRead(ProviderSummary):
    description: str | None
    headquarters: str | None
    website_url: str
    brand_color: str
    model_count: int = 0
    last_verified_at: datetime | None = None


class ProviderPage(ApiModel):
    data: list[ProviderRead]
    page: PageMeta


class ChannelRead(ApiModel):
    id: str
    slug: str
    name: str
    channel_type: str
    base_url: str | None
    provider: ProviderSummary


class ChannelPage(ApiModel):
    data: list[ChannelRead]
    page: PageMeta


class FamilySummary(ApiModel):
    id: str
    slug: str
    name: str


class FamilyRead(FamilySummary):
    description: str | None
    provider: ProviderSummary
    version_count: int = 0


class FamilyPage(ApiModel):
    data: list[FamilyRead]
    page: PageMeta


class LifecycleRead(ApiModel):
    status: str
    deprecated_at: datetime | None
    retirement_at: datetime | None
    replaced_by: str | None = None


class AssessmentRead(ApiModel):
    id: str
    status: str
    basis: str
    evidence_url: str
    verified_at: datetime


class PriceTierRead(ApiModel):
    name: str
    conditions: dict[str, Any]
    input_rate: Decimal | None
    cached_input_rate: Decimal | None
    cache_write_rate: Decimal | None
    cache_write_5m_rate: Decimal | None
    cache_write_1h_rate: Decimal | None
    output_rate: Decimal | None


class PriceScheduleRead(ApiModel):
    id: str
    currency: str
    unit_tokens: int
    effective_from: datetime | None
    effective_to: datetime | None
    verified_at: datetime
    source_url: str
    tiers: list[PriceTierRead]


class OfferingRead(ApiModel):
    id: str
    channel: str
    channel_name: str
    api_model_id: str
    id_type: str
    status: str
    features: list[AssessmentRead]
    pricing: list[PriceScheduleRead]


class UseCaseRead(ApiModel):
    id: str
    basis: str


class ModelLimitsRead(ApiModel):
    context_window: int | None
    max_output_tokens: int | None


class ModelParametersRead(ApiModel):
    total: int | None
    active: int | None


class DistributionRead(ApiModel):
    weight_access: str
    license_name: str | None


class ModelVersionRead(ApiModel):
    id: str
    slug: str
    provider: ProviderSummary
    family: FamilySummary
    display_name: str
    version_name: str
    description: str | None
    release_date: date | None
    first_seen_at: datetime
    lifecycle: LifecycleRead
    model_type: str
    offerings: list[OfferingRead]
    capabilities: list[AssessmentRead]
    input_modalities: list[str] | None
    output_modalities: list[str] | None
    use_cases: list[UseCaseRead]
    limits: ModelLimitsRead
    parameters: ModelParametersRead
    distribution: DistributionRead
    confidence: str
    verified_at: datetime | None
    strengths: list[dict[str, str]] = Field(
        default_factory=list,
        description="Strongest evidence basis per strength dimension. See /v1/strengths.",
    )
    freshness: dict[str, Any] | None = None


class ProviderDetail(ProviderRead):
    channels: list[dict[str, Any]]
    families: list[dict[str, Any]]
    models: list[ModelVersionRead]
    sources: list[dict[str, Any]]


class EvidenceRead(ApiModel):
    id: str
    field_name: str
    raw_value: str | None
    normalized_value: str | None
    source_location: str | None
    confidence: str
    verified_at: datetime
    source_name: str
    source_url: str


class ChangeRead(ApiModel):
    id: str
    entity_type: str
    entity_id: str
    event_type: str
    field_name: str | None
    previous_value: dict[str, Any] | None
    current_value: dict[str, Any] | None
    source_url: str | None
    effective_at: datetime | None
    discovered_at: datetime
    confidence: str


class AliasBindingRead(ApiModel):
    id: str
    alias: str
    channel: str
    valid_from: datetime
    valid_to: datetime | None
    confirmed_at: datetime
    source_url: str


class LifecycleEventRead(ApiModel):
    id: str
    previous_status: str | None
    current_status: str
    effective_at: datetime | None
    discovered_at: datetime
    source_url: str


class ModelVersionDetail(ModelVersionRead):
    evidence: list[EvidenceRead]
    changes: list[ChangeRead]
    alias_bindings: list[AliasBindingRead]
    lifecycle_history: list[LifecycleEventRead]


class ModelVersionPage(ApiModel):
    data: list[ModelVersionRead]
    page: PageMeta


class OfferingPage(ApiModel):
    data: list[dict[str, Any]]
    page: PageMeta


class ChangePage(ApiModel):
    data: list[ChangeRead]
    page: PageMeta


class HealthRead(ApiModel):
    status: str
    catalog_version: str
    providers: int
    model_versions: int
    last_verified_at: datetime | None


class ErrorDetail(ApiModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str


class ErrorResponse(ApiModel):
    error: ErrorDetail

