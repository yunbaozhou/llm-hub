from datetime import date
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from llm_hub.domain.enums import IdentifierType, LifecycleStatus, Modality, ModelType, WeightAccess


class ManualModelWrite(BaseModel):
    provider_id: str
    family_id: str
    source_id: str
    channel_id: str
    external_id: str = Field(min_length=1, max_length=240)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=180)
    display_name: str = Field(min_length=1, max_length=240)
    version_name: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=4000)
    release_date: date | None = None
    lifecycle_status: LifecycleStatus
    model_type: ModelType = ModelType.UNKNOWN
    context_window: int | None = Field(default=None, ge=1)
    max_output_tokens: int | None = Field(default=None, ge=1)
    total_parameters: int | None = Field(default=None, ge=1)
    active_parameters: int | None = Field(default=None, ge=1)
    input_modalities: list[Modality] = Field(default_factory=list)
    output_modalities: list[Modality] = Field(default_factory=list)
    weight_access: WeightAccess = WeightAccess.UNKNOWN
    license_name: str | None = Field(default=None, max_length=160)
    offering_id: str | None = None
    api_model_id: str = Field(min_length=1, max_length=240)
    id_type: IdentifierType = IdentifierType.FIXED
    offering_status: LifecycleStatus
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("input_modalities", "output_modalities")
    @classmethod
    def unique_modalities(cls, value: list[Modality]) -> list[Modality]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def active_parameters_do_not_exceed_total(self) -> "ManualModelWrite":
        if (
            self.total_parameters is not None
            and self.active_parameters is not None
            and self.active_parameters > self.total_parameters
        ):
            raise ValueError("active_parameters cannot exceed total_parameters")
        return self


class ManualAction(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ManualProviderWrite(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    headquarters: str | None = Field(default=None, max_length=120)
    website_url: str = Field(min_length=1, max_length=500)
    brand_color: str = Field(default="#147d64", pattern=r"^#[0-9a-fA-F]{6}$")
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("slug", "name", "website_url", "brand_color")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        return value.strip()

    @field_validator("description", "headquarters")
    @classmethod
    def normalize_optional_strings(cls, value: str | None) -> str | None:
        normalized = value.strip() if value else ""
        return normalized or None

    @field_validator("website_url")
    @classmethod
    def validate_website_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("website_url must be an absolute HTTP or HTTPS URL")
        return value


class SubscriptionCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(default="", max_length=160)
    note: str | None = Field(default=None, max_length=2000)

