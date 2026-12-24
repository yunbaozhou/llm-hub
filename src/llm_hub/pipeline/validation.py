from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlparse

from llm_hub.connectors.base import CandidateAssessment, CandidateModel
from llm_hub.domain.enums import (
    AssessmentStatus,
    EvidenceBasis,
    LifecycleStatus,
    Modality,
    ModelCapabilityType,
    ModelType,
    OfferingFeatureType,
    UseCaseType,
    WeightAccess,
)


@dataclass(frozen=True)
class ValidationIssue:
    field: str
    message: str


def validate_candidate(
    candidate: CandidateModel, official_domains: list[str]
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not candidate.external_id.strip():
        issues.append(ValidationIssue("external_id", "API model identifier is required."))
    if not candidate.display_name.strip():
        issues.append(ValidationIssue("display_name", "Display name is required."))
    if candidate.lifecycle_status not in {item.value for item in LifecycleStatus}:
        issues.append(ValidationIssue("lifecycle_status", "Lifecycle value is not supported."))
    if candidate.context_window is not None and candidate.context_window <= 0:
        issues.append(ValidationIssue("context_window", "Context window must be positive."))
    if candidate.max_output_tokens is not None and candidate.max_output_tokens <= 0:
        issues.append(ValidationIssue("max_output_tokens", "Maximum output must be positive."))
    if candidate.total_parameters is not None and candidate.total_parameters <= 0:
        issues.append(ValidationIssue("total_parameters", "Total parameters must be positive."))
    if candidate.active_parameters is not None and candidate.active_parameters <= 0:
        issues.append(ValidationIssue("active_parameters", "Active parameters must be positive."))
    if (
        candidate.total_parameters is not None
        and candidate.active_parameters is not None
        and candidate.active_parameters > candidate.total_parameters
    ):
        issues.append(
            ValidationIssue(
                "active_parameters",
                "Active parameters cannot exceed total parameters.",
            )
        )
    if candidate.model_type is not None and candidate.model_type not in _values(ModelType):
        issues.append(ValidationIssue("model_type", "Model type is not supported."))
    if candidate.weight_access is not None and candidate.weight_access not in _values(WeightAccess):
        issues.append(ValidationIssue("weight_access", "Weight access value is not supported."))
    for field_name, modalities in (
        ("input_modalities", candidate.input_modalities),
        ("output_modalities", candidate.output_modalities),
    ):
        if modalities is not None and not set(modalities) <= _values(Modality):
            issues.append(ValidationIssue(field_name, "One or more modalities are not supported."))
    issues.extend(
        _validate_assessments(
            "capabilities", candidate.capabilities, _values(ModelCapabilityType)
        )
    )
    issues.extend(
        _validate_assessments(
            "offering_features", candidate.offering_features, _values(OfferingFeatureType)
        )
    )
    use_case_ids = [item.id for item in candidate.use_cases]
    if len(use_case_ids) != len(set(use_case_ids)):
        issues.append(ValidationIssue("use_cases", "Duplicate use cases are not allowed."))
    if not set(use_case_ids) <= _values(UseCaseType):
        issues.append(ValidationIssue("use_cases", "One or more use cases are not supported."))
    if any(item.basis not in _values(EvidenceBasis) for item in candidate.use_cases):
        issues.append(ValidationIssue("use_cases", "Use case basis is not supported."))
    hostname = (urlparse(candidate.source_url).hostname or "").lower()
    is_official = any(
        hostname == domain or hostname.endswith(f".{domain}") for domain in official_domains
    )
    if not is_official:
        issues.append(
            ValidationIssue("source_url", "Evidence is not hosted on an official domain.")
        )
    return issues


def _validate_assessments(
    field_name: str,
    assessments: list[CandidateAssessment],
    allowed_ids: set[str],
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    identifiers = [item.id for item in assessments]
    if len(identifiers) != len(set(identifiers)):
        issues.append(ValidationIssue(field_name, f"Duplicate {field_name} are not allowed."))
    if not set(identifiers) <= allowed_ids:
        issues.append(ValidationIssue(field_name, f"One or more {field_name} are not supported."))
    if any(item.status not in _values(AssessmentStatus) for item in assessments):
        issues.append(ValidationIssue(field_name, "Assessment status is not supported."))
    if any(item.basis not in _values(EvidenceBasis) for item in assessments):
        issues.append(ValidationIssue(field_name, "Assessment basis is not supported."))
    return issues


def _values(enum_type: type[StrEnum]) -> set[str]:
    return {item.value for item in enum_type}


def validate_batch(candidates: list[CandidateModel], previous_count: int) -> list[ValidationIssue]:
    if not candidates:
        return [ValidationIssue("batch", "An empty result cannot replace published data.")]
    identifiers = [item.external_id for item in candidates]
    if len(set(identifiers)) != len(identifiers):
        return [ValidationIssue("batch", "Duplicate API model identifiers were returned.")]
    if previous_count >= 10 and len(candidates) < previous_count * 0.5:
        return [ValidationIssue("batch", "Record count dropped by more than 50 percent.")]
    return []

