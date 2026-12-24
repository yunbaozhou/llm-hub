"""Apply reviewed facts only to missing fields, retaining evidence and change events."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select

from llm_hub.database import SessionLocal
from llm_hub.domain.enums import (
    EvidenceBasis,
    Modality,
    ModelCapabilityType,
    ModelType,
    UseCaseType,
    WeightAccess,
)
from llm_hub.models import (
    ChangeEvent,
    Channel,
    FieldEvidence,
    ModelCapability,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    Provider,
    Source,
)

FIELDS = {
    "context_window", "max_output_tokens", "total_parameters", "active_parameters",
    "license_name", "input_modalities", "output_modalities", "model_type", "weight_access",
    "description", "use_cases",
}
INTEGER_FIELDS = {"context_window", "max_output_tokens", "total_parameters", "active_parameters"}


def evidence_source(
    session: Any, provider: Any, fact: dict[str, Any], source_type: str,
) -> Source:
    url = fact["source_url"]
    third_party = source_type == "third_party_catalog"
    identity = provider.slug + url if third_party else url
    prefix = "cross-catalog-" if third_party else "official-enrichment-"
    source_slug = prefix + hashlib.sha256(identity.encode()).hexdigest()[:24]
    source = session.scalar(select(Source).where(Source.slug == source_slug))
    if source is None:
        label = "third-party catalog" if third_party else "verified model card"
        source = Source(
            provider_id=provider.id, slug=source_slug,
            name=f"{provider.name} {label}",
            source_type=source_type, url=url,
            official_domains=[] if third_party else [urlsplit(url).hostname],
            adapter="document", enabled=False, priority=20 if third_party else 100,
            last_success_at=datetime.fromisoformat(fact["verified_at"]),
        )
        session.add(source)
        session.flush()
    if source.provider_id != provider.id:
        raise ValueError("Evidence source belongs to another provider")
    return source


def apply_facts(
    session: Any, facts: list[dict[str, Any]], conflicts: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """The caller validates snapshot provenance and owns the transaction."""
    counts: Counter[str] = Counter()
    for fact in facts:
        provider = session.scalar(select(Provider).where(Provider.slug == fact["provider"]))
        if provider is None:
            raise ValueError(f"Unknown provider: {fact['provider']}")
        version = session.scalar(select(ModelVersion).where(
            ModelVersion.provider_id == provider.id,
            ModelVersion.external_id == fact["model_external_id"],
        ))
        if version is None:
            raise ValueError(f"Unknown model: {fact['model_external_id']}")
        field = fact["field"]
        value = fact["value"]
        if field not in FIELDS | {"capability"}:
            raise ValueError(f"Unsupported field: {field}")
        if field in INTEGER_FIELDS and (type(value) is not int or value <= 0):
            raise ValueError(f"Invalid positive integer: {field}")
        if field in {"input_modalities", "output_modalities"} and (
            not isinstance(value, list) or not value or set(value) - set(Modality)
        ):
            raise ValueError("Unsupported modality")
        if field == "capability" and value not in set(ModelCapabilityType):
            raise ValueError("Unsupported capability")
        if field == "model_type" and value not in set(ModelType):
            raise ValueError("Unsupported model type")
        if field == "weight_access" and value not in set(WeightAccess):
            raise ValueError("Unsupported weight access")
        if field == "use_cases" and (
            not isinstance(value, list) or not value or any(
                not isinstance(item, dict) or set(item) != {"id", "basis"}
                or item["id"] not in set(UseCaseType)
                or item["basis"] not in set(EvidenceBasis)
                for item in value
            )
        ):
            raise ValueError("Unsupported use case")
        if field == "capability":
            existing = session.scalar(select(ModelCapability).where(
                ModelCapability.model_version_id == version.id,
                ModelCapability.capability_id == value,
            ))
            if existing is not None:
                counts["unchanged"] += 1
                continue
            previous = None
        else:
            previous = getattr(version, field)
            placeholders = (None, "", [], "unknown")
            if field == "license_name":
                placeholders += ("Open Weight", "Open Source")
            if previous not in placeholders:
                counts["unchanged" if previous == value else "conflicts_preserved"] += 1
                if previous != value and conflicts is not None:
                    conflicts.append({
                        "model_external_id": version.external_id, "field": field,
                        "existing": previous, "official_value": value,
                        "source_url": fact["source_url"], "quote": fact["quote"],
                    })
                continue
        verified = datetime.fromisoformat(fact["verified_at"])
        url = fact["source_url"]
        source_type = fact.get("source_type", "official_documentation")
        source = evidence_source(session, provider, fact, source_type)
        confidence = "medium" if source_type == "third_party_catalog" else "high"
        if field == "capability":
            session.add(ModelCapability(
                model_version_id=version.id, source_id=source.id, capability_id=value,
                status="supported", basis=fact.get("basis", "provider_declared"), evidence_url=url,
                verified_at=verified,
            ))
            evidence_field = f"capability:{value}"
        else:
            setattr(version, field, value)
            evidence_field = field
        evidence = session.scalar(select(FieldEvidence).where(
            FieldEvidence.model_version_id == version.id,
            FieldEvidence.source_id == source.id,
            FieldEvidence.field_name == evidence_field,
        ))
        if evidence is None:
            session.add(FieldEvidence(
                model_version_id=version.id, source_id=source.id, field_name=evidence_field,
                raw_value=fact["quote"], normalized_value=json.dumps(value, ensure_ascii=False),
                source_location=url, parser_version="official-enrichment-v1",
                confidence=confidence, verified_at=verified,
            ))
        key = hashlib.sha256(json.dumps(
            [version.id, field, value, url], sort_keys=True
        ).encode()).hexdigest()
        if session.scalar(select(ChangeEvent).where(ChangeEvent.idempotency_key == key)) is None:
            session.add(ChangeEvent(
                idempotency_key=key, entity_type="model_version", entity_id=version.id,
                event_type="metadata_enriched", field_name=evidence_field,
                previous_value={"value": previous}, current_value={"value": value},
                source_url=url, confidence=confidence,
            ))
        session.flush()
        counts["fields_filled"] += 1
        counts[f"field:{field}"] += 1
    return dict(counts)


def validate_snapshots(root: Path, facts: list[dict[str, Any]]) -> None:
    manifest = json.loads((root / "raw/2026-10-22/manifest.json").read_text(encoding="utf-8"))
    sources = {item["key"]: item for item in manifest}
    for fact in facts:
        source = sources[fact["source_key"]]
        if source.get("status") != 200 or source["provider"] != fact["provider"]:
            raise ValueError("Invalid source registration")
        if source["url"] != fact["source_url"]:
            raise ValueError("Source URL mismatch")
        raw = root / "raw/2026-10-22" / source["file"]
        if hashlib.sha256(raw.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError("Raw snapshot hash mismatch")
        text = raw.with_suffix(".txt").read_text(encoding="utf-8")
        if not fact["quote"] or fact["quote"] not in text:
            raise ValueError(f"Quote absent from snapshot: {fact['source_key']}/{fact['field']}")


def audit(session: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    for cls in (Provider, ModelFamily, Channel, ModelVersion, Offering, OfferingPriceSchedule):
        rows = session.scalars(select(cls)).all()
        fields: dict[str, int] = {}
        for column in cls.__table__.columns:
            values = [getattr(row, column.name) for row in rows]
            fields[column.name] = sum(value in (None, "", [], "unknown") for value in values)
        result[cls.__tablename__] = {"count": len(rows), "missing_by_field": fields}
    versions = session.scalars(select(ModelVersion)).all()
    api_versions = set(session.scalars(select(Offering.model_version_id)).all())
    capability_versions = set(session.scalars(select(ModelCapability.model_version_id)).all())
    result["models_without_api_id"] = sum(row.id not in api_versions for row in versions)
    result["models_without_capabilities"] = sum(
        row.id not in capability_versions for row in versions
    )
    result["remaining_model_gaps"] = [
        {"external_id": row.external_id, "missing_fields": [
            field for field in sorted(FIELDS)
            if getattr(row, field) in (None, "", [], "unknown")
        ], "has_api_id": row.id in api_versions,
         "has_capabilities": row.id in capability_versions}
        for row in versions
    ]
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    facts = json.loads((root / "verified-facts.json").read_text(encoding="utf-8"))
    validate_snapshots(root, facts)
    if args.apply:
        backup = Path("llm_hub.pre-official-enrichment-20261022.db")
        if not backup.exists():
            with sqlite3.connect("llm_hub.db") as src, sqlite3.connect(backup) as dest:
                src.backup(dest)
    with SessionLocal() as session:
        before = audit(session)
        conflicts: list[dict[str, Any]] = []
        counts = apply_facts(session, facts, conflicts)
        after = audit(session)
        if args.apply:
            session.commit()
        else:
            session.rollback()
    report = {
        "applied": args.apply, "counts": counts, "conflicts": conflicts,
        "before": before, "after": after,
    }
    report_path = root / ("applied-report.json" if args.apply else "preview-report.json")
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
