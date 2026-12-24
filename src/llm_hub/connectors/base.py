from dataclasses import dataclass, field
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class CandidateAssessment:
    id: str
    status: str = "supported"
    basis: str = "provider_declared"


@dataclass(frozen=True)
class CandidateUseCase:
    id: str
    basis: str = "provider_declared"


@dataclass(frozen=True)
class CandidateModel:
    provider_slug: str
    external_id: str
    display_name: str
    family_name: str
    source_url: str
    lifecycle_status: str = "unknown"
    release_date: date | None = None
    model_type: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    total_parameters: int | None = None
    active_parameters: int | None = None
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None
    weight_access: str | None = None
    license_name: str | None = None
    capabilities: list[CandidateAssessment] = field(default_factory=list)
    offering_features: list[CandidateAssessment] = field(default_factory=list)
    use_cases: list[CandidateUseCase] = field(default_factory=list)
    raw: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class FetchResult:
    body: bytes
    content_type: str
    etag: str | None
    last_modified: str | None
    status_code: int


class Connector(Protocol):
    parser_version: str
    monitor_only: bool

    def fetch(self, etag: str | None, last_modified: str | None) -> FetchResult: ...

    def parse(self, result: FetchResult) -> list[CandidateModel]: ...

