from datetime import date, datetime
from typing import Any

from pydantic import Field

from llm_hub.api.schemas import ApiModel


class FreshnessRead(ApiModel):
    verified_at: datetime | None
    age_days: int | None
    state: str = Field(description="fresh (<=180 days), aging (<=365), stale or unverified.")


class StrengthBrief(ApiModel):
    dimension: str
    label: str
    basis: str


class StrengthRead(StrengthBrief):
    group: str
    basis_label: str
    summary: str | None
    evidence_url: str
    source_name: str
    verified_at: datetime


class BenchmarkRead(ApiModel):
    benchmark: str
    name: str
    dimension: str | None
    score: float | None
    unit: str | None
    setting: str | None
    reported_by: str = Field(description="independent or provider.")
    evidence_url: str
    source_name: str
    published_at: date | None


class PriceBrief(ApiModel):
    currency: str
    unit_tokens: int
    input: float | None
    cached_input: float | None
    output: float | None
    tier_count: int


class PriceTierBrief(ApiModel):
    name: str
    conditions: dict[str, Any]
    input: float | None
    cached_input: float | None
    output: float | None


class PriceRead(PriceBrief):
    tier: str
    tiers: list[PriceTierBrief]
    source_url: str
    verified_at: datetime


class ProviderBrief(ApiModel):
    slug: str
    name: str
    logo_url: str | None = None


class LimitsRead(ApiModel):
    context_window: int | None
    max_output_tokens: int | None


class CallRead(ApiModel):
    channel: str
    channel_name: str
    channel_type: str
    api_model_id: str
    id_type: str
    status: str


class ModelCard(ApiModel):
    id: str
    slug: str
    name: str
    provider: ProviderBrief
    family: str
    api_model_id: str | None
    summary: str | None
    status: str
    retirement_at: datetime | None = None
    replaced_by: str | None = None
    archived: bool = Field(
        default=False, description="Retired, or not verified for over a year. Hidden by default."
    )
    release_date: date | None
    strengths: list[StrengthBrief]
    limits: LimitsRead
    input_modalities: list[str] | None
    weight_access: str
    pricing: PriceBrief | None
    freshness: FreshnessRead


class ModelCardList(ApiModel):
    data: list[ModelCard]


class ModelProfile(ApiModel):
    id: str
    slug: str
    name: str
    provider: ProviderBrief
    family: str
    summary: str | None
    release_date: date | None
    lifecycle: dict[str, Any]
    call: list[CallRead]
    limits: LimitsRead
    modalities: dict[str, list[str] | None]
    capabilities: list[str]
    features: list[str]
    pricing: PriceRead | None
    strengths: list[StrengthRead]
    benchmarks: list[BenchmarkRead]
    distribution: dict[str, Any]
    freshness: FreshnessRead
    links: dict[str, str]


class DimensionRead(ApiModel):
    id: str
    group: str
    label: str
    description: str
    model_count: int


class StrengthIndex(ApiModel):
    bases: list[dict[str, Any]]
    groups: list[dict[str, str]]
    dimensions: list[DimensionRead]
    benchmarks: list[dict[str, Any]]


class Recommendation(ApiModel):
    rank: int
    id: str
    slug: str
    name: str
    provider: ProviderBrief
    api_model_id: str | None
    summary: str | None
    matched: list[StrengthRead]
    missing: list[str]
    other_strengths: list[StrengthBrief]
    limits: LimitsRead
    pricing: PriceBrief | None
    freshness: FreshnessRead
    links: dict[str, str]


class RecommendationList(ApiModel):
    query: dict[str, Any]
    method: str
    total_matches: int
    data: list[Recommendation]


class Comparison(ApiModel):
    models: list[ModelProfile]
    strength_matrix: list[dict[str, Any]]
    not_found: list[str]
