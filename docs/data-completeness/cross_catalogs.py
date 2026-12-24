"""Cross-check registered catalogs using exact, provider-scoped identities only."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import select

from llm_hub.database import SessionLocal
from llm_hub.models import ChangeEvent, Channel, FieldEvidence, ModelVersion, Offering, Provider

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw/2026-10-22/catalogs"
PROVIDERS = {
    "openai": "openai", "anthropic": "anthropic", "google": "google",
    "mistral-ai": "mistral", "deepseek": "deepseek", "moonshot-ai": "moonshotai",
    "alibaba": "alibaba", "zhipu-ai": "zhipuai", "cohere": "cohere",
    "upstage": "upstage", "minimax": "minimax", "xai": "xai",
    "meta": "meta", "nvidia": "nvidia", "ai21-labs": "ai21",
    "bytedance": "volcengine", "amazon": "amazon-bedrock", "databricks": "databricks",
}
ROUTER_PREFIXES = {
    **{key: value for key, value in PROVIDERS.items()},
    "mistral-ai": "mistralai", "alibaba": "qwen", "zhipu-ai": "z-ai",
    "meta": "meta-llama", "microsoft": "microsoft", "ibm": "ibm-granite",
    "lg-ai-research": "lgai", "tii": "tiiuae", "amazon": "amazon",
    "bytedance": "bytedance", "ai21-labs": "ai21", "databricks": "databricks",
}


def identity(value: str) -> str:
    # Case and typographic hyphens change presentation, not version identity.
    return value.casefold().translate(str.maketrans({"‑": "-", "–": "-"}))


def load_catalogs() -> tuple[dict, dict, dict, dict]:
    manifest = {item["key"]: item for item in json.loads(
        (RAW / "manifest.json").read_text(encoding="utf-8")
    )}
    payloads = {}
    for key, source in manifest.items():
        raw = (RAW / f"{key}.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != source["sha256"]:
            raise ValueError(f"Snapshot changed: {key}")
        payloads[key] = json.loads(raw)
    return payloads["models-dev"], payloads["openrouter"], payloads["litellm"], manifest


def candidates(
    provider: str, external: str, dev: dict, router: dict, lite: dict,
) -> list[dict[str, Any]]:
    target = identity(external)
    native = PROVIDERS.get(provider)
    prefix = ROUTER_PREFIXES.get(provider)
    result = []
    # Only native provider records establish native limits. Aggregator records
    # can corroborate modalities/reasoning, not a provider's serving limits.
    for catalog_provider in [native, "openrouter"] if native else ["openrouter"]:
        for key, row in dev.get(catalog_provider, {}).get("models", {}).items():
            matches = identity(key) == target if catalog_provider == native else (
                prefix is not None and identity(key) == identity(prefix + "/" + external)
            )
            canonical = row.get("canonical_model_id", "")
            if catalog_provider == native and canonical:
                canonical_matches = (
                    identity(canonical).split("/", 1)[-1] == target.split("/", 1)[-1]
                )
                # Explicit canonical binding overrides a coincidentally matching
                # alias: current limits must not leak into an older release.
                matches = canonical_matches
            if matches:
                values = {
                    "input_modalities": row.get("modalities", {}).get("input"),
                    "output_modalities": row.get("modalities", {}).get("output"),
                    "reasoning": row.get("reasoning"),
                }
                if catalog_provider == native:
                    values.update({
                        "context_window": row.get("limit", {}).get("context"),
                        "max_output_tokens": row.get("limit", {}).get("output"),
                        "weight_access": "open" if row.get("open_weights") is True else None,
                    })
                result.append({"source_key": "models-dev",
                               "path": [catalog_provider, "models", key],
                               "row": row, "values": values})
    for index, row in enumerate(router["data"]):
        matches = bool(prefix) and identity(row["id"]) == identity(prefix + "/" + external)
        matches |= bool(row.get("hugging_face_id")) and (
            identity(row["hugging_face_id"]) == target
        )
        if matches:
            architecture = row.get("architecture", {})
            result.append({
                "source_key": "openrouter", "path": ["data", index], "row": row,
                "values": {
                    "input_modalities": architecture.get("input_modalities"),
                    "output_modalities": architecture.get("output_modalities"),
                    "reasoning": (
                        True if "reasoning" in row.get("supported_parameters", []) else None
                    ),
                },
            })
    if native:
        for key, row in lite.items():
            if not isinstance(row, dict):
                continue
            native_names = {native}
            if native == "cohere":
                native_names.add("cohere_chat")
            if identity(key) not in {target, identity(native + "/" + external)}:
                continue
            if row.get("litellm_provider") not in native_names:
                continue
            values = {
                "max_output_tokens": row.get("max_output_tokens"),
                "weight_access": None,
                "reasoning": row.get("supports_reasoning"),
            }
            # max_input_tokens is not necessarily the combined context window.
            if row.get("mode") == "chat":
                values["model_type"] = "generative"
            result.append({"source_key": "litellm", "path": [key], "row": row, "values": values})
    return result


def build_facts(session: Any) -> tuple[list[dict], dict]:
    dev, router, lite, manifest = load_catalogs()
    facts = []
    matched = []
    disagreements = []
    for model, provider in session.execute(
        select(ModelVersion, Provider).join(Provider, Provider.id == ModelVersion.provider_id)
    ):
        rows = candidates(provider.slug, model.external_id, dev, router, lite)
        if not rows:
            continue
        matched.append({"provider": provider.slug, "external_id": model.external_id,
                        "matches": [{"source": row["source_key"], "path": row["path"]}
                                    for row in rows]})
        # A native ID must appear literally in two native-provider records.
        # A canonical alias link alone cannot confirm an API-to-release mapping.
        native = PROVIDERS.get(provider.slug)
        native_rows = [row for row in rows if (
            row["source_key"] == "models-dev" and row["path"][0] == native
            and identity(row["path"][-1]) == identity(model.external_id)
        ) or row["source_key"] == "litellm"]
        if len({row["source_key"] for row in native_rows}) >= 2:
            native_row = next(row for row in native_rows if row["source_key"] == "models-dev")
            native_id = native_row["path"][-1]
            citations = [{
                "source_key": row["source_key"], "path": row["path"],
                "source_url": manifest[row["source_key"]]["url"],
                "quote": json.dumps(row["row"], ensure_ascii=False, sort_keys=True),
                "verified_at": manifest[row["source_key"]]["fetched_at"],
            } for row in native_rows]
            facts.append({
                "provider": provider.slug, "model_external_id": model.external_id,
                "field": "api_model_id", "value": native_id, **citations[0],
                "confidence": "medium", "basis": "editorial",
                "source_type": "third_party_catalog", "citations": citations,
            })
        for field in ("input_modalities", "output_modalities", "max_output_tokens", "reasoning"):
            groups: dict[str, list[dict]] = {}
            for row in rows:
                value = row["values"].get(field)
                if value is None:
                    continue
                if isinstance(value, list):
                    if not value or set(value) - {"text", "image", "audio", "video", "file"}:
                        continue
                    value = [item for item in ("text", "image", "audio", "video", "file")
                             if item in value]
                groups.setdefault(json.dumps(value, sort_keys=True), []).append(row)
            if len(groups) > 1:
                disagreements.append({"external_id": model.external_id, "field": field,
                                      "values": list(groups)})
                continue
            for encoded, support in groups.items():
                if len({row["source_key"] for row in support}) < 2:
                    continue
                value = json.loads(encoded)
                if value is False:
                    continue
                actual_field = "capability" if field == "reasoning" else field
                actual_value = "reasoning" if field == "reasoning" else value
                citations = []
                for row in support:
                    citations.append({
                        "source_key": row["source_key"], "path": row["path"],
                        "source_url": manifest[row["source_key"]]["url"],
                        "quote": json.dumps(row["row"], ensure_ascii=False, sort_keys=True),
                        "verified_at": manifest[row["source_key"]]["fetched_at"],
                    })
                facts.append({
                    "provider": provider.slug, "model_external_id": model.external_id,
                    "field": actual_field, "value": actual_value, **citations[0],
                    "confidence": "medium", "basis": "editorial",
                    "source_type": "third_party_catalog", "citations": citations,
                })
                if field == "output_modalities" and value == ["text"]:
                    facts.append({
                        **facts[-1], "field": "model_type", "value": "generative",
                        "basis": "rule_derived",
                        "derivation": "Two exact-model catalogs declare generated text output.",
                    })
    return facts, {"matched_models": matched, "disagreements": disagreements}


def apply_api_ids(session: Any, facts: list[dict]) -> dict:
    counts: Counter[str] = Counter()
    for fact in facts:
        provider = session.scalar(select(Provider).where(Provider.slug == fact["provider"]))
        model = session.scalar(select(ModelVersion).where(
            ModelVersion.provider_id == provider.id,
            ModelVersion.external_id == fact["model_external_id"],
        ))
        channel = session.scalar(select(Channel).where(
            Channel.provider_id == provider.id, Channel.channel_type == "native",
        ))
        if channel is None:
            counts["missing_native_channel"] += 1
            continue
        existing = session.scalar(select(Offering).where(
            Offering.channel_id == channel.id, Offering.api_model_id == fact["value"],
        ))
        if existing:
            if existing.model_version_id != model.id:
                counts["api_binding_conflicts_preserved"] += 1
            else:
                counts["api_unchanged"] += 1
            continue
        # Catalog inclusion does not prove active service, fixed revision, or
        # an effective date. Preserve uncertainty explicitly.
        offering = Offering(
            model_version_id=model.id, channel_id=channel.id,
            api_model_id=fact["value"], id_type="channel", status=fact.get("status", "unknown"),
        )
        session.add(offering)
        session.flush()
        key = hashlib.sha256(json.dumps(
            ["cross-catalog-api", channel.id, fact["value"], model.id]
        ).encode()).hexdigest()
        session.add(ChangeEvent(
            idempotency_key=key, entity_type="offering", entity_id=offering.id,
            event_type="api_identifier_discovered", field_name="api_model_id",
            previous_value={"value": None}, current_value={"value": fact["value"]},
            source_url=fact["source_url"], confidence=fact.get("confidence", "medium"),
        ))
        counts["api_ids_added"] += 1
    session.flush()
    return dict(counts)


def supplemental_ids() -> list[dict]:
    raw = RAW.parent
    manifest = {item["key"]: item for item in json.loads(
        (raw / "manifest.json").read_text(encoding="utf-8")
    )}
    bindings = json.loads((ROOT / "native-bindings.json").read_text(encoding="utf-8"))
    facts = []
    for provider, external, api_id, source_key in bindings:
        source = manifest[source_key]
        snapshot = raw / source["file"]
        if hashlib.sha256(snapshot.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError("Official snapshot changed")
        if source["provider"] != provider or source["status"] != 200:
            raise ValueError("Official source registration mismatch")
        text = snapshot.with_suffix(".txt").read_text(encoding="utf-8")
        # Reviewed bindings above tie the dated release to the official table.
        # Include the next line with the explicit retirement date for Mistral.
        pattern = r"^.*\b" + re.escape(api_id) + r"\b[^\n]*(?:\n[^\n]+)?"
        match = re.search(pattern, text, re.M)
        if not match:
            raise ValueError(f"Native identifier evidence missing: {api_id}")
        citation = {
            "source_key": source_key, "source_url": source["url"], "quote": match.group(0),
            "verified_at": source["fetched_at"],
        }
        facts.append({
            "provider": provider, "model_external_id": external, "field": "api_model_id",
            "value": api_id, "status": "retired", "confidence": "high",
            "source_type": "official_documentation", "basis": "provider_declared",
            **citation, "citations": [citation],
        })
    return facts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("enrich_catalog", ROOT / "enrich_catalog.py")
    assert spec and spec.loader
    importer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(importer)
    if args.apply:
        backup = Path("llm_hub.pre-cross-catalogs-20261022.db")
        if not backup.exists():
            with sqlite3.connect("llm_hub.db") as src, sqlite3.connect(backup) as dest:
                src.backup(dest)
    with SessionLocal() as session:
        facts, review = build_facts(session)
        facts += supplemental_ids()
        before = importer.audit(session)
        conflicts = []
        counts = importer.apply_facts(
            session, [fact for fact in facts if fact["field"] != "api_model_id"], conflicts,
        )
        counts.update(apply_api_ids(
            session, [fact for fact in facts if fact["field"] == "api_model_id"],
        ))
        # Add every corroborating source to field-level provenance, including
        # facts already present. No extra change events for corroboration.
        evidence_added = 0
        for fact in facts:
            provider = session.scalar(select(Provider).where(Provider.slug == fact["provider"]))
            model = session.scalar(select(ModelVersion).where(
                ModelVersion.provider_id == provider.id,
                ModelVersion.external_id == fact["model_external_id"],
            ))
            field = fact["field"]
            if field not in {"capability", "api_model_id"} and (
                getattr(model, field) != fact["value"]
            ):
                continue
            if field == "api_model_id" and session.scalar(select(Offering).where(
                Offering.model_version_id == model.id, Offering.api_model_id == fact["value"],
            )) is None:
                continue
            evidence_field = f"capability:{fact['value']}" if field == "capability" else field
            for citation in fact["citations"]:
                source = importer.evidence_source(
                    session, provider, citation, fact["source_type"],
                )
                existing = session.scalar(select(FieldEvidence).where(
                    FieldEvidence.model_version_id == model.id,
                    FieldEvidence.source_id == source.id,
                    FieldEvidence.field_name == evidence_field,
                ))
                if existing is None:
                    session.add(FieldEvidence(
                        model_version_id=model.id, source_id=source.id, field_name=evidence_field,
                        raw_value=citation["quote"], normalized_value=json.dumps(fact["value"]),
                        source_location=citation["source_url"] + (
                            "#" + json.dumps(citation["path"]) if "path" in citation else ""
                        ),
                        parser_version="cross-catalog-v1", confidence=fact["confidence"],
                        verified_at=importer.datetime.fromisoformat(citation["verified_at"]),
                    ))
                    session.flush()
                    evidence_added += 1
        after = importer.audit(session)
        if args.apply:
            session.commit()
        else:
            session.rollback()
    report = {
        "applied": args.apply, "counts": counts, "corroborating_evidence_added": evidence_added,
        "conflicts": conflicts, "before": before, "after": after, **review,
    }
    report_name = "cross-catalog-applied.json" if args.apply else "cross-catalog-preview.json"
    for name, value in [("cross-catalog-facts.json", facts), (report_name, report)]:
        (ROOT / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    print(json.dumps({"facts": len(facts), "matched": len(review["matched_models"]),
                      "counts": counts, "evidence": evidence_added}))


if __name__ == "__main__":
    main()
