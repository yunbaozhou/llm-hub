"""Load the curated flagship profiles under ``llm_hub/data/flagships``.

Each JSON file covers one provider and was checked against the sources it
names on its ``verified_at`` date. Loading is idempotent: existing versions are
updated in place and their declared strengths, benchmark results and prices are
replaced by what the file says.
"""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from llm_hub.catalog.provider_metadata import provider_description
from llm_hub.domain.enums import (
    Modality,
    ModelCapabilityType,
    OfferingFeatureType,
    WeightAccess,
)
from llm_hub.domain.strengths import BENCHMARKS, DIMENSIONS, StrengthBasis
from llm_hub.models import (
    BenchmarkResult,
    ChangeEvent,
    Channel,
    FieldEvidence,
    LifecycleEvent,
    ModelCapability,
    ModelFamily,
    ModelStrength,
    ModelVersion,
    Offering,
    OfferingFeature,
    OfferingPriceSchedule,
    OfferingPriceTier,
    Provider,
    Source,
)

DATA_DIRECTORY = Path(__file__).resolve().parents[1] / "data" / "flagships"
PARSER_VERSION = "flagships-v1"


class FlagshipDataError(ValueError):
    """Raised when a data file breaks the loader's contract."""


def load_flagship_files(directory: Path = DATA_DIRECTORY) -> list[dict[str, Any]]:
    documents = []
    for path in sorted(directory.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        validate_document(document, path.name)
        documents.append(document)
    return documents


def validate_document(document: dict[str, Any], name: str) -> None:
    sources = document.get("sources", {})
    if "docs" not in sources:
        raise FlagshipDataError(f"{name}: a 'docs' source is required")
    defaults = document.get("defaults", {})
    for model in document["models"]:
        item = {**defaults, **model}
        label = f"{name}:{model.get('id')}"
        for key in ("id", "name", "family", "summary"):
            if not item.get(key):
                raise FlagshipDataError(f"{label}: missing {key}")
        _check(label, item.get("input_modalities") or [], Modality, "modality")
        _check(label, item.get("capabilities") or [], ModelCapabilityType, "capability")
        _check(label, item.get("features") or [], OfferingFeatureType, "feature")
        _check(label, [item.get("weight_access", "unknown")], WeightAccess, "weight access")
        for strength in item.get("strengths", []):
            if strength["dimension"] not in DIMENSIONS:
                raise FlagshipDataError(f"{label}: unknown dimension {strength['dimension']}")
            if strength.get("source", "docs") not in sources:
                raise FlagshipDataError(f"{label}: unknown source {strength.get('source')}")
        for result in item.get("benchmarks", []):
            if result["benchmark"] not in BENCHMARKS:
                raise FlagshipDataError(f"{label}: unknown benchmark {result['benchmark']}")
            if result["source"] not in sources:
                raise FlagshipDataError(f"{label}: unknown source {result['source']}")


def _check(label: str, values: list[str], enum: type, kind: str) -> None:
    allowed = {item.value for item in enum}  # type: ignore[attr-defined]
    invalid = sorted(set(values) - allowed)
    if invalid:
        raise FlagshipDataError(f"{label}: unknown {kind} {', '.join(invalid)}")


def seed_flagships(session: Session, directory: Path = DATA_DIRECTORY) -> int:
    """Upsert every curated profile. Returns the number of model versions touched."""
    touched = 0
    for document in load_flagship_files(directory):
        touched += _FlagshipLoader(session, document).run()
    session.flush()
    return touched


class _FlagshipLoader:
    def __init__(self, session: Session, document: dict[str, Any]):
        self.session = session
        self.document = document
        self.verified_at = datetime.combine(
            date.fromisoformat(document["verified_at"]), datetime.min.time(), tzinfo=UTC
        )
        self.provider = self._ensure_provider(document["provider"])
        self.sources = {
            key: self._ensure_source(key, item) for key, item in document["sources"].items()
        }
        self.native = self._ensure_channel(
            f"{self.provider.slug}-native",
            f"{self.provider.name} API",
            "native",
            self.provider,
            self.provider.website_url,
        )
        self.channels = {
            slug: self._ensure_channel(
                slug,
                item["name"],
                item["type"],
                self._provider_by_slug(item["provider"]),
                item.get("base_url"),
            )
            for slug, item in document.get("extra_channels", {}).items()
        }

    def run(self) -> int:
        defaults = self.document.get("defaults", {})
        for model in self.document["models"]:
            self._upsert_model({**defaults, **model})
        return len(self.document["models"])

    # --- reference rows -------------------------------------------------

    def _ensure_provider(self, item: dict[str, Any]) -> Provider:
        provider = self.session.scalar(select(Provider).where(Provider.slug == item["slug"]))
        if provider:
            return provider
        provider = Provider(
            slug=item["slug"],
            name=item["name"],
            description=provider_description(item["slug"], item["name"]),
            headquarters=item.get("headquarters"),
            website_url=item["website"],
        )
        self.session.add(provider)
        self.session.flush()
        return provider

    def _provider_by_slug(self, slug: str) -> Provider:
        provider = self.session.scalar(select(Provider).where(Provider.slug == slug))
        if not provider:
            raise FlagshipDataError(f"channel owner {slug} is not in the catalog")
        return provider

    def _ensure_source(self, key: str, item: dict[str, Any]) -> Source:
        slug = f"{self.provider.slug}-flagship-{key}"
        official = item["kind"] != "independent"
        source = self.session.scalar(select(Source).where(Source.slug == slug))
        if not source:
            source = Source(provider_id=self.provider.id, slug=slug)
            self.session.add(source)
        source.name = item["name"]
        source.url = item["url"]
        source.source_type = "documentation" if official else "independent"
        source.official_domains = [urlsplit(item["url"]).hostname or ""]
        source.adapter = "official_document" if official else "manual_reference"
        source.enabled = official
        source.priority = 80 if official else 20
        source.last_success_at = self.verified_at
        self.session.flush()
        return source

    def _ensure_channel(
        self, slug: str, name: str, kind: str, owner: Provider, base_url: str | None
    ) -> Channel:
        channel = self.session.scalar(select(Channel).where(Channel.slug == slug))
        if channel:
            return channel
        channel = Channel(
            provider_id=owner.id, slug=slug, name=name, channel_type=kind, base_url=base_url
        )
        self.session.add(channel)
        self.session.flush()
        return channel

    def _ensure_family(self, name: str) -> ModelFamily:
        slug = _slug(name)
        family = self.session.scalar(
            select(ModelFamily).where(
                ModelFamily.provider_id == self.provider.id, ModelFamily.slug == slug
            )
        )
        if family:
            return family
        family = ModelFamily(
            provider_id=self.provider.id,
            slug=slug,
            name=name,
            description=f"{name} model family from {self.provider.name}.",
        )
        self.session.add(family)
        self.session.flush()
        return family

    # --- model rows -----------------------------------------------------

    def _upsert_model(self, item: dict[str, Any]) -> None:
        docs = self.sources["docs"]
        doc_url = item.get("doc_url") or docs.url
        release_date = (
            date.fromisoformat(item["release_date"]) if item.get("release_date") else None
        )
        family = self._ensure_family(item["family"])
        version = self.session.scalar(
            select(ModelVersion).where(
                ModelVersion.provider_id == self.provider.id,
                ModelVersion.external_id == item["id"],
            )
        )
        created = version is None
        if version is None:
            version = ModelVersion(
                provider_id=self.provider.id,
                external_id=item["id"],
                slug=f"{self.provider.slug}-{_slug(item['id'])}",
                first_seen_at=self.verified_at,
                lifecycle_status=item.get("status", "active"),
                use_cases=[],
            )
            self.session.add(version)
        version.family_id = family.id
        version.display_name = item["name"]
        version.version_name = item["name"]
        version.description = item["summary"]["en"]
        version.summary_zh = item["summary"]["zh"]
        version.release_date = release_date
        version.verified_at = self.verified_at
        version.lifecycle_status = item.get("status", "active")
        version.deprecated_at = _moment(item.get("deprecated_at"))
        version.retirement_at = _moment(item.get("retirement_at"))
        version.replaced_by = item.get("replaced_by")
        version.model_type = item.get("model_type", "generative")
        version.context_window = item.get("context_window")
        version.max_output_tokens = item.get("max_output_tokens")
        version.total_parameters = item.get("total_parameters")
        version.active_parameters = item.get("active_parameters")
        version.input_modalities = item.get("input_modalities")
        version.output_modalities = item.get("output_modalities")
        version.weight_access = item.get("weight_access", "unknown")
        version.license_name = item.get("license_name")
        version.confidence = "high"
        self.session.flush()

        channel = self.channels[item["channel"]] if item.get("channel") else self.native
        primary = self._ensure_offering(
            version, channel, item["id"], item.get("id_type", "fixed"), version.lifecycle_status
        )
        for extra in item.get("offerings_extra", []):
            extra_channel = self.channels[extra["channel"]] if extra.get("channel") else channel
            self._ensure_offering(
                version,
                extra_channel,
                extra["api_model_id"],
                extra.get("id_type", "fixed"),
                version.lifecycle_status,
            )

        self._replace_assessments(version, primary, item, docs, doc_url)
        self._replace_pricing(primary, item.get("pricing"))
        self._replace_strengths(version, item, doc_url)
        self._replace_benchmarks(version, item)
        self._replace_evidence(version, item, docs, doc_url, primary.api_model_id)
        if created:
            self._record_discovery(version, doc_url)

    def _ensure_offering(
        self, version: ModelVersion, channel: Channel, api_model_id: str, id_type: str, status: str
    ) -> Offering:
        offering = self.session.scalar(
            select(Offering).where(
                Offering.channel_id == channel.id, Offering.api_model_id == api_model_id
            )
        )
        if not offering:
            offering = Offering(
                channel_id=channel.id, api_model_id=api_model_id, valid_from=self.verified_at
            )
            self.session.add(offering)
        offering.model_version_id = version.id
        offering.id_type = id_type
        offering.status = status
        self.session.flush()
        return offering

    def _replace_assessments(
        self,
        version: ModelVersion,
        offering: Offering,
        item: dict[str, Any],
        source: Source,
        doc_url: str,
    ) -> None:
        self.session.execute(
            delete(ModelCapability).where(ModelCapability.model_version_id == version.id)
        )
        self.session.execute(
            delete(OfferingFeature).where(OfferingFeature.offering_id == offering.id)
        )
        shared = {
            "source_id": source.id,
            "status": "supported",
            "basis": "provider_declared",
            "evidence_url": doc_url,
            "verified_at": self.verified_at,
        }
        for capability in item.get("capabilities") or []:
            self.session.add(
                ModelCapability(model_version_id=version.id, capability_id=capability, **shared)
            )
        for feature in item.get("features") or []:
            self.session.add(OfferingFeature(offering_id=offering.id, feature_id=feature, **shared))

    def _replace_pricing(self, offering: Offering, pricing: dict[str, Any] | None) -> None:
        for schedule in list(
            self.session.scalars(
                select(OfferingPriceSchedule).where(
                    OfferingPriceSchedule.offering_id == offering.id
                )
            )
        ):
            self.session.delete(schedule)
        self.session.flush()
        if not pricing:
            return
        schedule = OfferingPriceSchedule(
            offering_id=offering.id,
            source_id=self.sources[pricing.get("source", "docs")].id,
            currency=pricing["currency"],
            unit_tokens=1_000_000,
            verified_at=self.verified_at,
        )
        for position, tier in enumerate(pricing["tiers"]):
            schedule.tiers.append(
                OfferingPriceTier(
                    position=position,
                    name=tier["name"],
                    conditions=tier.get("conditions", {}),
                    input_rate=_decimal(tier.get("input")),
                    cached_input_rate=_decimal(tier.get("cached_input")),
                    output_rate=_decimal(tier.get("output")),
                )
            )
        self.session.add(schedule)

    def _replace_strengths(self, version: ModelVersion, item: dict[str, Any], doc_url: str) -> None:
        self.session.execute(
            delete(ModelStrength).where(
                ModelStrength.model_version_id == version.id,
                ModelStrength.basis == StrengthBasis.PROVIDER_DECLARED,
            )
        )
        for strength in item.get("strengths", []):
            source = self.sources[strength.get("source", "docs")]
            self.session.add(
                ModelStrength(
                    model_version_id=version.id,
                    dimension_id=strength["dimension"],
                    basis=StrengthBasis.PROVIDER_DECLARED,
                    summary_en=strength["en"],
                    summary_zh=strength["zh"],
                    evidence_url=doc_url if "source" not in strength else source.url,
                    source_name=source.name,
                    verified_at=self.verified_at,
                )
            )

    def _replace_benchmarks(self, version: ModelVersion, item: dict[str, Any]) -> None:
        self.session.execute(
            delete(BenchmarkResult).where(BenchmarkResult.model_version_id == version.id)
        )
        for result in item.get("benchmarks", []):
            source = self.sources[result["source"]]
            published = result.get("published_at")
            self.session.add(
                BenchmarkResult(
                    model_version_id=version.id,
                    benchmark_id=result["benchmark"],
                    score=Decimal(str(result["score"])),
                    setting=result.get("setting", ""),
                    reported_by=result["reported_by"],
                    evidence_url=source.url,
                    source_name=source.name,
                    published_at=date.fromisoformat(published) if published else None,
                    verified_at=self.verified_at,
                )
            )

    def _replace_evidence(
        self,
        version: ModelVersion,
        item: dict[str, Any],
        docs: Source,
        doc_url: str,
        api_model_id: str,
    ) -> None:
        self.session.execute(
            delete(FieldEvidence).where(
                FieldEvidence.model_version_id == version.id,
                FieldEvidence.parser_version == PARSER_VERSION,
            )
        )
        self.session.flush()
        overrides = dict(item.get("evidence", {}))
        if item.get("release_source"):
            overrides["release_date"] = item["release_source"]
        values: dict[str, object | None] = {
            "display_name": item["name"],
            "description": item["summary"]["en"],
            "api_model_id": api_model_id,
            "lifecycle_status": version.lifecycle_status,
            "release_date": item.get("release_date"),
            "context_window": item.get("context_window"),
            "max_output_tokens": item.get("max_output_tokens"),
            "input_modalities": ",".join(item.get("input_modalities") or []) or None,
            "output_modalities": ",".join(item.get("output_modalities") or []) or None,
            "weight_access": item.get("weight_access"),
            "license_name": item.get("license_name"),
            "total_parameters": item.get("total_parameters"),
            "active_parameters": item.get("active_parameters"),
        }
        taken = {
            (row.field_name, row.source_id)
            for row in self.session.scalars(
                select(FieldEvidence).where(FieldEvidence.model_version_id == version.id)
            )
        }
        for field_name, value in values.items():
            if value is None:
                continue
            source = self.sources[overrides[field_name]] if field_name in overrides else docs
            if (field_name, source.id) in taken:
                continue
            self.session.add(
                FieldEvidence(
                    model_version_id=version.id,
                    source_id=source.id,
                    field_name=field_name,
                    raw_value=str(value),
                    normalized_value=str(value),
                    source_location=doc_url if source is docs else source.url,
                    parser_version=PARSER_VERSION,
                    confidence="high" if source.source_type != "independent" else "medium",
                    verified_at=self.verified_at,
                )
            )

    def _record_discovery(self, version: ModelVersion, doc_url: str) -> None:
        key = hashlib.sha256(f"flagship:{self.provider.slug}:{version.external_id}".encode())
        if self.session.scalar(
            select(ChangeEvent).where(ChangeEvent.idempotency_key == key.hexdigest())
        ):
            return
        self.session.add(
            ChangeEvent(
                idempotency_key=key.hexdigest(),
                entity_type="model_version",
                entity_id=version.id,
                event_type="model_discovered",
                current_value={
                    "display_name": version.display_name,
                    "status": version.lifecycle_status,
                },
                source_url=doc_url,
                effective_at=self.verified_at,
                discovered_at=self.verified_at,
                confidence="high",
            )
        )
        self.session.add(
            LifecycleEvent(
                model_version_id=version.id,
                previous_status=None,
                current_status=version.lifecycle_status,
                effective_at=self.verified_at,
                discovered_at=self.verified_at,
                source_url=doc_url,
            )
        )


def _moment(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.combine(date.fromisoformat(value), datetime.min.time(), tzinfo=UTC)


def _decimal(value: object | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
