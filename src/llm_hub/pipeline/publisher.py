import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.connectors.base import CandidateAssessment, CandidateModel
from llm_hub.models import (
    ChangeEvent,
    Channel,
    FieldEvidence,
    LifecycleEvent,
    ModelCapability,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingFeature,
    Provider,
    Source,
)

TRACKED_FIELDS = (
    "display_name",
    "release_date",
    "lifecycle_status",
    "model_type",
    "context_window",
    "max_output_tokens",
    "total_parameters",
    "active_parameters",
    "input_modalities",
    "output_modalities",
    "weight_access",
    "license_name",
    "use_cases",
)


class Publisher:
    def __init__(self, session: Session) -> None:
        self.session = session

    def publish(self, source: Source, candidates: list[CandidateModel]) -> tuple[int, int]:
        provider = self.session.scalar(select(Provider).where(Provider.id == source.provider_id))
        if not provider:
            raise ValueError("Source provider does not exist.")
        channel = self._channel(provider)
        created = 0
        updated = 0
        for candidate in candidates:
            version = self.session.scalar(
                select(ModelVersion).where(
                    ModelVersion.provider_id == provider.id,
                    ModelVersion.external_id == candidate.external_id,
                )
            )
            is_new = version is None
            metadata_changed = False
            if version is None:
                family = self._family(provider, candidate.family_name)
                version = ModelVersion(
                    provider_id=provider.id,
                    family_id=family.id,
                    external_id=candidate.external_id,
                    slug=self._unique_slug(provider.slug, candidate.display_name),
                    display_name=candidate.display_name,
                    version_name=candidate.display_name,
                    release_date=candidate.release_date,
                    first_seen_at=datetime.now(UTC),
                    verified_at=datetime.now(UTC),
                    lifecycle_status=candidate.lifecycle_status,
                    model_type=candidate.model_type or "unknown",
                    context_window=candidate.context_window,
                    max_output_tokens=candidate.max_output_tokens,
                    total_parameters=candidate.total_parameters,
                    active_parameters=candidate.active_parameters,
                    input_modalities=candidate.input_modalities,
                    output_modalities=candidate.output_modalities,
                    weight_access=candidate.weight_access or "unknown",
                    license_name=candidate.license_name,
                    use_cases=[
                        {"id": item.id, "basis": item.basis}
                        for item in candidate.use_cases
                    ],
                    confidence="high",
                )
                self.session.add(version)
                self.session.flush()
                offering = Offering(
                    model_version_id=version.id,
                    channel_id=channel.id,
                    api_model_id=candidate.external_id,
                    id_type="fixed",
                    status=candidate.lifecycle_status,
                    valid_from=version.first_seen_at,
                )
                self.session.add(offering)
                self.session.flush()
                self._event(version, "model_discovered", None, self._state(version), source.url)
                self.session.add(
                    LifecycleEvent(
                        model_version_id=version.id,
                        previous_status=None,
                        current_status=version.lifecycle_status,
                        effective_at=version.first_seen_at,
                        discovered_at=version.first_seen_at,
                        source_url=source.url,
                    )
                )
                created += 1
            else:
                before = self._state(version)
                metadata_changed = self._apply_candidate(version, candidate)
                version.verified_at = datetime.now(UTC)
                if metadata_changed:
                    self._event(
                        version,
                        "metadata_changed",
                        before,
                        self._state(version),
                        source.url,
                    )
                    if before["lifecycle_status"] != version.lifecycle_status:
                        self.session.add(
                            LifecycleEvent(
                                model_version_id=version.id,
                                previous_status=str(before["lifecycle_status"]),
                                current_status=version.lifecycle_status,
                                effective_at=datetime.now(UTC),
                                discovered_at=datetime.now(UTC),
                                source_url=source.url,
                            )
                        )
                    updated += 1
                offering = self._offering(version, channel, candidate)
            capability_changed = self._upsert_capabilities(
                version, source, candidate.capabilities
            )
            feature_changed = self._upsert_offering_features(
                offering, version, source, candidate.offering_features
            )
            if not is_new and not metadata_changed and (capability_changed or feature_changed):
                updated += 1
            self._upsert_evidence(version, source, candidate)
        source.last_success_at = datetime.now(UTC)
        self.session.commit()
        return created, updated

    def _channel(self, provider: Provider) -> Channel:
        channel = self.session.scalar(
            select(Channel).where(
                Channel.provider_id == provider.id,
                Channel.channel_type == "native",
            )
        )
        if channel:
            return channel
        channel = Channel(
            provider_id=provider.id,
            slug=f"{provider.slug}-native",
            name=f"{provider.name} API",
            channel_type="native",
            base_url=provider.website_url,
        )
        self.session.add(channel)
        self.session.flush()
        return channel

    def _family(self, provider: Provider, family_name: str) -> ModelFamily:
        family_slug = _slug(family_name)
        family = self.session.scalar(
            select(ModelFamily).where(
                ModelFamily.provider_id == provider.id, ModelFamily.slug == family_slug
            )
        )
        if family:
            return family
        family = ModelFamily(
            provider_id=provider.id,
            slug=family_slug,
            name=family_name,
            description=f"Automatically discovered {family_name} family.",
        )
        self.session.add(family)
        self.session.flush()
        return family

    def _offering(
        self, version: ModelVersion, channel: Channel, candidate: CandidateModel
    ) -> Offering:
        offering = self.session.scalar(
            select(Offering).where(
                Offering.channel_id == channel.id,
                Offering.api_model_id == candidate.external_id,
            )
        )
        if offering:
            return offering
        offering = Offering(
            model_version_id=version.id,
            channel_id=channel.id,
            api_model_id=candidate.external_id,
            id_type="fixed",
            status=candidate.lifecycle_status,
            valid_from=version.first_seen_at,
        )
        self.session.add(offering)
        self.session.flush()
        return offering

    def _unique_slug(self, provider_slug: str, display_name: str) -> str:
        base = f"{provider_slug}-{_slug(display_name)}"
        candidate = base
        suffix = 2
        while self.session.scalar(select(ModelVersion.id).where(ModelVersion.slug == candidate)):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    @staticmethod
    def _apply_candidate(version: ModelVersion, candidate: CandidateModel) -> bool:
        values: dict[str, Any] = {
            "display_name": candidate.display_name,
            "version_name": candidate.display_name,
            "release_date": candidate.release_date,
            "lifecycle_status": candidate.lifecycle_status,
        }
        optional_values = {
            "model_type": candidate.model_type,
            "context_window": candidate.context_window,
            "max_output_tokens": candidate.max_output_tokens,
            "total_parameters": candidate.total_parameters,
            "active_parameters": candidate.active_parameters,
            "input_modalities": candidate.input_modalities,
            "output_modalities": candidate.output_modalities,
            "weight_access": candidate.weight_access,
            "license_name": candidate.license_name,
            "use_cases": (
                [{"id": item.id, "basis": item.basis} for item in candidate.use_cases]
                if candidate.use_cases
                else None
            ),
        }
        values.update({key: value for key, value in optional_values.items() if value is not None})
        changed = any(getattr(version, key) != value for key, value in values.items())
        for key, value in values.items():
            setattr(version, key, value)
        return changed

    def _upsert_evidence(
        self, version: ModelVersion, source: Source, candidate: CandidateModel
    ) -> None:
        now = datetime.now(UTC)
        supplied_fields = {
            "display_name",
            "release_date",
            "lifecycle_status",
            *(
                field_name
                for field_name, value in {
                    "model_type": candidate.model_type,
                    "context_window": candidate.context_window,
                    "max_output_tokens": candidate.max_output_tokens,
                    "total_parameters": candidate.total_parameters,
                    "active_parameters": candidate.active_parameters,
                    "input_modalities": candidate.input_modalities,
                    "output_modalities": candidate.output_modalities,
                    "weight_access": candidate.weight_access,
                    "license_name": candidate.license_name,
                    "use_cases": candidate.use_cases or None,
                }.items()
                if value is not None
            ),
        }
        for field_name in TRACKED_FIELDS:
            if field_name not in supplied_fields:
                continue
            value = getattr(version, field_name)
            normalized = json.dumps(value, default=str, ensure_ascii=False)
            evidence = self.session.scalar(
                select(FieldEvidence).where(
                    FieldEvidence.model_version_id == version.id,
                    FieldEvidence.field_name == field_name,
                    FieldEvidence.source_id == source.id,
                )
            )
            if evidence is None:
                evidence = FieldEvidence(
                    model_version_id=version.id,
                    source_id=source.id,
                    field_name=field_name,
                    raw_value=normalized,
                    normalized_value=normalized,
                    source_location=candidate.source_url,
                    parser_version="connector-v1",
                    confidence="high",
                    verified_at=now,
                )
                self.session.add(evidence)
            else:
                evidence.raw_value = normalized
                evidence.normalized_value = normalized
                evidence.source_location = candidate.source_url
                evidence.verified_at = now

    def _upsert_capabilities(
        self,
        version: ModelVersion,
        source: Source,
        assessments: list[CandidateAssessment],
    ) -> bool:
        now = datetime.now(UTC)
        changed = False
        for assessment in assessments:
            record = self.session.scalar(
                select(ModelCapability).where(
                    ModelCapability.model_version_id == version.id,
                    ModelCapability.capability_id == assessment.id,
                )
            )
            before = None if record is None else {"status": record.status, "basis": record.basis}
            after = {"status": assessment.status, "basis": assessment.basis}
            if record is None:
                record = ModelCapability(
                    model_version_id=version.id,
                    source_id=source.id,
                    capability_id=assessment.id,
                    status=assessment.status,
                    basis=assessment.basis,
                    evidence_url=source.url,
                    verified_at=now,
                )
                self.session.add(record)
            else:
                record.source_id = source.id
                record.status = assessment.status
                record.basis = assessment.basis
                record.evidence_url = source.url
                record.verified_at = now
            if before != after:
                changed = True
                self._assessment_event(
                    version, "capability_changed", assessment.id, before, after, source.url
                )
        return changed

    def _upsert_offering_features(
        self,
        offering: Offering,
        version: ModelVersion,
        source: Source,
        assessments: list[CandidateAssessment],
    ) -> bool:
        now = datetime.now(UTC)
        changed = False
        for assessment in assessments:
            record = self.session.scalar(
                select(OfferingFeature).where(
                    OfferingFeature.offering_id == offering.id,
                    OfferingFeature.feature_id == assessment.id,
                )
            )
            before = None if record is None else {"status": record.status, "basis": record.basis}
            after = {"status": assessment.status, "basis": assessment.basis}
            if record is None:
                record = OfferingFeature(
                    offering_id=offering.id,
                    source_id=source.id,
                    feature_id=assessment.id,
                    status=assessment.status,
                    basis=assessment.basis,
                    evidence_url=source.url,
                    verified_at=now,
                )
                self.session.add(record)
            else:
                record.source_id = source.id
                record.status = assessment.status
                record.basis = assessment.basis
                record.evidence_url = source.url
                record.verified_at = now
            if before != after:
                changed = True
                self._assessment_event(
                    version, "offering_feature_changed", assessment.id, before, after, source.url
                )
        return changed

    def _assessment_event(
        self,
        version: ModelVersion,
        event_type: str,
        field_name: str,
        before: dict[str, str] | None,
        after: dict[str, str],
        source_url: str,
    ) -> None:
        payload = json.dumps(after, sort_keys=True)
        event_key = hashlib.sha256(
            f"{version.id}:{event_type}:{field_name}:{payload}".encode()
        ).hexdigest()
        if self.session.scalar(
            select(ChangeEvent.id).where(ChangeEvent.idempotency_key == event_key)
        ):
            return
        self.session.add(
            ChangeEvent(
                idempotency_key=event_key,
                entity_type="model_version",
                entity_id=version.id,
                event_type=event_type,
                field_name=field_name,
                previous_value=before,
                current_value=after,
                source_url=source_url,
                effective_at=datetime.now(UTC),
                discovered_at=datetime.now(UTC),
                confidence="high",
            )
        )

    def _event(
        self,
        version: ModelVersion,
        event_type: str,
        before: dict[str, Any] | None,
        after: dict[str, Any],
        source_url: str,
    ) -> None:
        payload = json.dumps(after, sort_keys=True, default=str)
        event_key = hashlib.sha256(
            f"{version.id}:{event_type}:{payload}".encode()
        ).hexdigest()
        if self.session.scalar(
            select(ChangeEvent.id).where(ChangeEvent.idempotency_key == event_key)
        ):
            return
        self.session.add(
            ChangeEvent(
                idempotency_key=event_key,
                entity_type="model_version",
                entity_id=version.id,
                event_type=event_type,
                previous_value=before,
                current_value=after,
                source_url=source_url,
                effective_at=datetime.now(UTC),
                discovered_at=datetime.now(UTC),
                confidence="high",
            )
        )

    @staticmethod
    def _state(version: ModelVersion) -> dict[str, Any]:
        return {field: getattr(version, field) for field in TRACKED_FIELDS}


def _slug(value: str) -> str:
    return "-".join("".join(char.lower() if char.isalnum() else " " for char in value).split())

