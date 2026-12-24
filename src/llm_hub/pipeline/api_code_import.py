from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.domain.enums import (
    Modality,
    ModelCapabilityType,
    OfferingFeatureType,
    UseCaseType,
)
from llm_hub.models import (
    Channel,
    FieldEvidence,
    ModelCapability,
    ModelVersion,
    Offering,
    OfferingFeature,
    OfferingPriceSchedule,
    Provider,
    Source,
)


@dataclass(frozen=True)
class ApiCodeRecord:
    provider: str
    model_external_id: str
    display_name: str
    api_model_id: str
    id_type: str
    status: str
    source_url: str
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    license_name: str | None = None
    capabilities: list[str] = field(default_factory=list)
    offering_features: list[str] = field(default_factory=list)
    use_cases: list[str] = field(default_factory=list)


@dataclass
class ApiCodeImportStats:
    created: int = 0
    updated: int = 0
    removed_unverified: int = 0
    prices_moved: int = 0
    evidence: int = 0
    capabilities: int = 0
    offering_features: int = 0
    metadata_fields: int = 0


def load_api_codes(path: Path) -> list[ApiCodeRecord]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = [ApiCodeRecord(**item) for item in payload["records"]]
    identities = [(item.provider, item.model_external_id, item.api_model_id) for item in records]
    if len(identities) != len(set(identities)):
        raise ValueError("Official API code file contains duplicate records")
    for record in records:
        for field_name in ("context_window", "max_output_tokens"):
            value = getattr(record, field_name)
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError(f"{field_name} must be a positive integer")
        _validate_values("input modality", record.input_modalities, Modality)
        _validate_values("output modality", record.output_modalities, Modality)
        _validate_values("capability", record.capabilities, ModelCapabilityType)
        _validate_values("offering feature", record.offering_features, OfferingFeatureType)
        _validate_values("use case", record.use_cases, UseCaseType)
    return records


def import_api_codes(session: Session, path: Path) -> ApiCodeImportStats:
    records = load_api_codes(path)
    stats = ApiCodeImportStats()
    verified_offering_ids: set[str] = set()
    priced_model_version_ids: set[str] = set()
    tracker_placeholder_ids = _tracker_placeholder_ids(session)

    for record in records:
        provider = session.scalar(select(Provider).where(Provider.slug == record.provider))
        if provider is None:
            raise ValueError(f"Provider is missing: {record.provider}")
        version = session.scalar(
            select(ModelVersion).where(
                ModelVersion.provider_id == provider.id,
                ModelVersion.external_id == record.model_external_id,
            )
        )
        if version is None:
            raise ValueError(
                f"Model version is missing: {record.provider}/{record.model_external_id}"
            )
        if version.display_name != record.display_name:
            raise ValueError(
                f"Model display name mismatch for {record.provider}/"
                f"{record.model_external_id}: {version.display_name!r}"
            )
        channel = _native_channel(session, provider)
        source = _source(session, provider, record.source_url)
        offering, created = _upsert_offering(session, channel, version, record)
        verified_offering_ids.add(offering.id)
        if created:
            stats.created += 1
        else:
            stats.updated += 1
        if version.id not in priced_model_version_ids:
            stats.prices_moved += _move_tracker_prices(session, version, offering)
            priced_model_version_ids.add(version.id)
        stats.evidence += _evidence(session, version, source, record)
        stats.capabilities += _upsert_capabilities(session, version, source, record)
        stats.offering_features += _upsert_offering_features(
            session, offering, source, record
        )
        metadata_fields, metadata_evidence = _apply_model_metadata(
            session, version, source, record
        )
        stats.metadata_fields += metadata_fields
        stats.evidence += metadata_evidence

    session.flush()
    stats.removed_unverified = _remove_unverified_tracker_offerings(
        session, tracker_placeholder_ids, verified_offering_ids
    )
    session.commit()
    return stats


def _validate_values(
    name: str, values: list[str] | None, enum_type: type[StrEnum]
) -> None:
    allowed = {item.value for item in enum_type}
    invalid = sorted(set(values or []) - allowed)
    if invalid:
        raise ValueError(f"Unsupported {name}: {', '.join(invalid)}")


def _native_channel(session: Session, provider: Provider) -> Channel:
    channel = session.scalar(
        select(Channel).where(
            Channel.provider_id == provider.id,
            Channel.channel_type == "native",
        )
    )
    if channel is None:
        raise ValueError(f"Native channel is missing for provider {provider.slug}")
    return channel


def _source(session: Session, provider: Provider, url: str) -> Source:
    slug = f"official-api-codes-{provider.slug}"
    hostname = (urlsplit(url).hostname or "").lower()
    source = session.scalar(select(Source).where(Source.slug == slug))
    if source is None:
        source = Source(
            provider_id=provider.id,
            slug=slug,
            name=f"{provider.name} official API model catalog",
            source_type="official_documentation",
            url=url,
            official_domains=[hostname] if hostname else [],
            adapter="official_api_codes",
            schedule_minutes=1440,
            priority=100,
            enabled=True,
            last_success_at=datetime(2026, 10, 21, tzinfo=UTC),
        )
        session.add(source)
        session.flush()
    else:
        source.url = url
        source.official_domains = [hostname] if hostname else []
        source.last_success_at = datetime(2026, 10, 21, tzinfo=UTC)
    return source


def _upsert_offering(
    session: Session,
    channel: Channel,
    version: ModelVersion,
    record: ApiCodeRecord,
) -> tuple[Offering, bool]:
    offering = session.scalar(
        select(Offering).where(
            Offering.channel_id == channel.id,
            Offering.api_model_id == record.api_model_id,
        )
    )
    if offering is not None and offering.model_version_id != version.id:
        raise ValueError(
            f"API code {record.api_model_id} is already assigned to another model"
        )
    created = offering is None
    if offering is None:
        offering = Offering(
            model_version_id=version.id,
            channel_id=channel.id,
            api_model_id=record.api_model_id,
            id_type=record.id_type,
            status=record.status,
            valid_from=None,
        )
        session.add(offering)
        session.flush()
    else:
        offering.id_type = record.id_type
        offering.status = record.status
    return offering, created


def _move_tracker_prices(
    session: Session, version: ModelVersion, target: Offering
) -> int:
    schedules = session.scalars(
        select(OfferingPriceSchedule)
        .join(Offering)
        .join(Source)
        .where(
            Offering.model_version_id == version.id,
            Source.adapter == "airelease_snapshot_pricing",
            OfferingPriceSchedule.offering_id != target.id,
        )
    ).all()
    for schedule in schedules:
        schedule.offering = target
    return len(schedules)


def _evidence(
    session: Session,
    version: ModelVersion,
    source: Source,
    record: ApiCodeRecord,
) -> int:
    field_name = f"api_model_id:{record.api_model_id}"[:100]
    evidence = session.scalar(
        select(FieldEvidence).where(
            FieldEvidence.model_version_id == version.id,
            FieldEvidence.field_name == field_name,
            FieldEvidence.source_id == source.id,
        )
    )
    created = evidence is None
    if evidence is None:
        evidence = FieldEvidence(
            model_version_id=version.id,
            source_id=source.id,
            field_name=field_name,
            parser_version="official-api-codes-v1",
            confidence="high",
        )
        session.add(evidence)
    evidence.raw_value = record.api_model_id
    evidence.normalized_value = record.api_model_id
    evidence.source_location = record.source_url
    evidence.verified_at = datetime(2026, 10, 21, tzinfo=UTC)
    return int(created)


def _upsert_capabilities(
    session: Session,
    version: ModelVersion,
    source: Source,
    record: ApiCodeRecord,
) -> int:
    created = 0
    for capability_id in record.capabilities:
        capability = session.scalar(
            select(ModelCapability).where(
                ModelCapability.model_version_id == version.id,
                ModelCapability.capability_id == capability_id,
            )
        )
        if capability is None:
            capability = ModelCapability(
                model_version_id=version.id,
                capability_id=capability_id,
                source_id=source.id,
                status="supported",
                basis="provider_declared",
                evidence_url=record.source_url,
            )
            session.add(capability)
            created += 1
        else:
            capability.source_id = source.id
            capability.status = "supported"
            capability.basis = "provider_declared"
            capability.evidence_url = record.source_url
            capability.verified_at = datetime(2026, 10, 21, tzinfo=UTC)
    return created


def _upsert_offering_features(
    session: Session,
    offering: Offering,
    source: Source,
    record: ApiCodeRecord,
) -> int:
    created = 0
    for feature_id in record.offering_features:
        feature = session.scalar(
            select(OfferingFeature).where(
                OfferingFeature.offering_id == offering.id,
                OfferingFeature.feature_id == feature_id,
            )
        )
        if feature is None:
            feature = OfferingFeature(
                offering_id=offering.id,
                feature_id=feature_id,
                source_id=source.id,
                status="supported",
                basis="provider_declared",
                evidence_url=record.source_url,
            )
            session.add(feature)
            created += 1
        else:
            feature.source_id = source.id
            feature.status = "supported"
            feature.basis = "provider_declared"
            feature.evidence_url = record.source_url
            feature.verified_at = datetime(2026, 10, 21, tzinfo=UTC)
    return created


def _apply_model_metadata(
    session: Session,
    version: ModelVersion,
    source: Source,
    record: ApiCodeRecord,
) -> tuple[int, int]:
    changed = 0
    evidence_created = 0
    for field_name in (
        "input_modalities",
        "output_modalities",
        "context_window",
        "max_output_tokens",
        "license_name",
    ):
        value = getattr(record, field_name)
        if value is None:
            continue
        if field_name in {"context_window", "max_output_tokens", "license_name"}:
            existing_value = getattr(version, field_name)
            if existing_value is not None and existing_value != value:
                continue
        if getattr(version, field_name) != value:
            setattr(version, field_name, value)
            changed += 1
        evidence_created += _metadata_evidence(
            session, version, source, field_name, value, record.source_url
        )

    if record.use_cases:
        existing = {item["id"]: item for item in (version.use_cases or [])}
        for use_case in record.use_cases:
            existing[use_case] = {"id": use_case, "basis": "provider_declared"}
        normalized = [existing[key] for key in sorted(existing)]
        if version.use_cases != normalized:
            version.use_cases = normalized
            changed += 1
        evidence_created += _metadata_evidence(
            session, version, source, "use_cases", normalized, record.source_url
        )
    return changed, evidence_created


def _metadata_evidence(
    session: Session,
    version: ModelVersion,
    source: Source,
    field_name: str,
    value: object,
    source_url: str,
) -> int:
    evidence = session.scalar(
        select(FieldEvidence).where(
            FieldEvidence.model_version_id == version.id,
            FieldEvidence.field_name == field_name,
            FieldEvidence.source_id == source.id,
        )
    )
    created = evidence is None
    if evidence is None:
        evidence = FieldEvidence(
            model_version_id=version.id,
            source_id=source.id,
            field_name=field_name,
            parser_version="official-api-codes-v2",
            confidence="high",
        )
        session.add(evidence)
    serialized = json.dumps(value, ensure_ascii=True, sort_keys=True)
    evidence.raw_value = serialized
    evidence.normalized_value = serialized
    evidence.source_location = source_url
    evidence.verified_at = datetime(2026, 10, 21, tzinfo=UTC)
    return int(created)


def _remove_unverified_tracker_offerings(
    session: Session,
    tracker_placeholder_ids: set[str],
    verified_offering_ids: set[str],
) -> int:
    removable_ids = tracker_placeholder_ids - verified_offering_ids
    offerings = session.scalars(select(Offering).where(Offering.id.in_(removable_ids))).all()
    for offering in offerings:
        session.delete(offering)
    return len(offerings)


def _tracker_placeholder_ids(session: Session) -> set[str]:
    return set(
        session.scalars(
            select(Offering.id)
            .join(ModelVersion)
            .where(
                Offering.id_type == "channel",
                Offering.status == "unknown",
                Offering.api_model_id == ModelVersion.external_id,
                Offering.price_schedules.any(
                    OfferingPriceSchedule.source.has(
                        Source.adapter == "airelease_snapshot_pricing"
                    )
                ),
            )
        )
        .all()
    )
