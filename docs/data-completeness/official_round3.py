"""Replay vendor-declared metadata and reviewed passages from official snapshots."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sqlite3
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select

from llm_hub.database import SessionLocal
from llm_hub.domain.enums import OfferingFeatureType
from llm_hub.models import (
    ChangeEvent,
    Channel,
    FieldEvidence,
    ModelCapability,
    ModelVersion,
    Offering,
    OfferingFeature,
    Provider,
)

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw/2026-10-22"
LICENSES = {
    "apache-2.0": "Apache-2.0", "mit": "MIT", "cc-by-nc-4.0": "CC-BY-NC-4.0",
    "jamba-open-model-license": "Jamba Open Model License",
    "nvidia-open-model-license": "NVIDIA Open Model License",
    "mrl": "Mistral Research License 0.1", "qwen": "Qwen License",
    "deepseek": "DeepSeek Model License",
}


def load_script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def metadata_facts(text: str) -> list[tuple[str, Any, str]]:
    """Only formal card metadata, never examples, benchmarks or inferred specs."""
    result: list[tuple[str, Any, str]] = []
    if text.startswith("{"):
        data = json.loads(text).get("cardData", {})
        pipeline = data.get("pipeline_tag")
        languages = data.get("language", [])
        license_id = data.get("license")
        license_key = "license_name" if license_id == "other" else "license"
        license_id = data.get(license_key)

        def quote(key: str) -> str:
            value = data[key]
            # The exact serialized field must occur in the saved JSON response.
            pattern = re.escape(json.dumps(key)) + r"\s*:\s*"
            pattern += r"\[[^\]]*\]" if isinstance(value, list) else re.escape(json.dumps(value))
            match = re.search(pattern, text)
            if match is None:
                raise ValueError(f"JSON field quote missing: {key}")
            return match.group(0)
    elif text.startswith("---\n"):
        header = text.split("---", 2)[1]

        def quote(key: str) -> str:
            match = re.search(r"^" + re.escape(key) + r":[^\n]*(?:\n[ \t]*-[^\n]+)*", header, re.M)
            return match.group(0) if match else ""

        pipeline = quote("pipeline_tag").partition(":")[2].strip()
        language_block = quote("language")
        languages = re.findall(r"^\s*-\s*([a-z]{2,3}(?:-[A-Za-z]+)?)\s*$", language_block, re.M)
        license_id = quote("license").partition(":")[2].strip()
        license_key = "license_name" if license_id == "other" else "license"
        license_id = quote(license_key).partition(":")[2].strip()
    else:
        return result
    if pipeline in {"text-generation", "image-text-to-text"}:
        result.extend([
            ("model_type", "generative", quote("pipeline_tag")),
            ("output_modalities", ["text"], quote("pipeline_tag")),
        ])
    # Formal natural-language declarations do not imply a thinking mode.
    # A list of training languages cannot override an explicit use restriction.
    if isinstance(languages, list) and len(set(languages)) >= 2 and not re.search(
        r"not intended to support multilingual|not intended for multilingual", text, re.I,
    ):
        result.append(("capability", "multilingual", quote("language")))
    if license_id in LICENSES:
        result.append(("license_name", LICENSES[license_id], quote(license_key)))
    return result


def declaration_facts(text: str, repository: str) -> list[tuple[str, Any, str]]:
    result: list[tuple[str, Any, str]] = []
    # These are named specification fields, not occurrences in usage examples.
    for direction in ("Input", "Output"):
        match = re.search(
            rf"^[ \t]*[-+]?\s*\*\*{direction} Type(?:\(s\))?:\*\*\s*([^\n]+)",
            text, re.M | re.I,
        )
        if match:
            tokens = re.split(r"[,/\s]+", match.group(1).strip().casefold().rstrip("."))
            tokens = [word.removesuffix("s") for word in tokens if word != "and"]
            if tokens and set(tokens) <= {"text", "image", "audio", "video"}:
                values = [word for word in ("text", "image", "audio", "video") if word in tokens]
                result.append((f"{direction.lower()}_modalities", values, match.group(0)))
    causal = re.search(r"^- Type: Causal Language Models?[^\n]*", text, re.M)
    if causal:
        result.extend([
            ("model_type", "generative", causal.group(0)),
            ("output_modalities", ["text"], causal.group(0)),
        ])
        if causal.group(0).strip() == "- Type: Causal Language Models":
            result.append(("input_modalities", ["text"], causal.group(0)))
    # Model Downloads tables: bind only the repository's own exact row.
    if re.search(r"\|[^\n]*Total Params[^\n]*Activated Params[^\n]*\|", text):
        row = re.search(
            r"^\|\s*" + re.escape(repository) + r"\s*\|\s*([\d.]+)([BT])\s*\|"
            r"\s*([\d.]+)([BT])\s*\|[^\n]+", text, re.M | re.I,
        )
        if row:
            for field, number, unit in [
                ("total_parameters", row.group(1), row.group(2)),
                ("active_parameters", row.group(3), row.group(4)),
            ]:
                value = int(Decimal(number) * (10**12 if unit.upper() == "T" else 10**9))
                result.append((field, value, row.group(0)))
    return result


def build_facts() -> list[dict[str, Any]]:
    manifest = {row["key"]: row for row in json.loads(
        (RAW / "manifest.json").read_text(encoding="utf-8"),
    )}
    bindings = json.loads((ROOT / "card-bindings.json").read_text(encoding="utf-8"))
    bindings += [["card-" + model, provider, model] for provider, model, _ in json.loads(
        (ROOT / "discovered-cards.json").read_text(encoding="utf-8"),
    )]
    bindings += [
        ["r3-chatglm", "zhipu-ai", "chatglm-6b"],
        ["r3-jamba-large", "ai21-labs", "jamba-1.5-large"],
        ["r3-jamba-mini", "ai21-labs", "jamba-1.5-mini"],
        ["r3-nemotron-ultra", "nvidia", "nvidia/llama-3.1-nemotron-ultra-253b-v1"],
        ["r3-cohere-r7b", "cohere", "command-r7b-12-2024"],
        ["mistral-large2", "mistral-ai", "mistral-large-2"],
        ["r3-mistral7", "mistral-ai", "mistral-7b"],
        ["r3-mixtral7-base", "mistral-ai", "mixtral-8×7b"],
        ["r3-mixtral22-base", "mistral-ai", "mixtral-8×22b"],
        ["r3-glm49b-base", "zhipu-ai", "glm-4-9b"],
        ["r3-gemma3-info", "google", "gemma-3-27b-it"],
    ]
    facts: list[dict[str, Any]] = []

    def add(key: str, provider: str, model: str, field: str, value: Any, quote: str) -> None:
        source = manifest[key]
        if source["provider"] != provider or source.get("status") != 200:
            raise ValueError(f"Unverified source: {key}")
        if field == "use_cases":
            value = [{"id": item, "basis": "provider_declared"} for item in value]
        facts.append({
            "provider": provider, "model_external_id": model, "field": field,
            "value": value, "quote": quote, "source_key": key,
            "source_url": source["url"], "verified_at": source["fetched_at"],
            "source_type": "official_documentation", "confidence": "high",
            "basis": "provider_declared",
        })

    for key, provider, model in bindings:
        if manifest.get(key, {}).get("status") != 200:
            continue
        text = (RAW / manifest[key]["file"]).with_suffix(".txt").read_text(encoding="utf-8")
        for field, value, quote in metadata_facts(text):
            add(key, provider, model, field, value, quote)
        repository = manifest[key]["url"].split("/raw/main/", 1)[0].rsplit("/", 1)[-1]
        for field, value, quote in declaration_facts(text, repository):
            add(key, provider, model, field, value, quote)
    for key, model in {
        "r3-gemini31pro": "gemini-3.1-pro", "r3-gemini3flash": "gemini-3.0-flash",
        "r3-gemini31lite": "gemini-3.1-flash-lite", "r3-gemini35lite": "gemini-3.5-flash-lite",
        "r3-gemini36": "gemini-3.6-flash", "r3-gemini25lite": "gemini-2.5-flash-lite",
        "google-gemini25": "gemini-2.5-flash", "google-gemini38": "gemini-3.8-flash",
        "google-gemini4": "gemini-4-argon",
    }.items():
        text = (RAW / manifest[key]["file"]).with_suffix(".txt").read_text(encoding="utf-8")
        for field, value, quote in google_specs(text):
            add(key, "google", model, field, value, quote)
            if field == "offering_feature":
                code = re.search(r"Model code\s+(gemini-[^\s]+)", text)
                if code is None:
                    raise ValueError(f"Missing API model code: {key}")
                facts[-1]["api_target"] = code.group(1)
    for key, model in {
        "r3-claude-opus45": "claude-opus-4.5", "r3-claude-opus46": "claude-opus-4.6",
        "r3-claude-opus47": "claude-opus-4.7", "r3-claude-opus48": "claude-opus-4.8",
        "r3-claude-opus5": "claude-opus-5", "r3-claude-sonnet45": "claude-sonnet-4.5",
        "r3-claude-sonnet46": "claude-sonnet-4.6", "r3-claude-sonnet5": "claude-sonnet-5",
        "r3-claude-haiku45": "claude-haiku-4.5", "r3-claude-mythos5": "claude-mythos-5",
        "r3-claude-mythos51": "claude-mythos-5.1", "r3-claude-fable5": "claude-fable-5",
    }.items():
        text = (RAW / manifest[key]["file"]).with_suffix(".txt").read_text(encoding="utf-8")
        for field, value, quote in claude_specs(text):
            add(key, "anthropic", model, field, value, quote)
            if field == "offering_feature":
                code = re.search(r"^Model ID: `([^`]+)`", text, re.M)
                if code is None:
                    raise ValueError(f"Missing API model ID: {key}")
                facts[-1]["api_target"] = code.group(1)
    for rule in json.loads((ROOT / "official-round3-rules.json").read_text(encoding="utf-8")):
        key, provider, models, field, value, pattern = rule[:6]
        text = (RAW / manifest[key]["file"]).with_suffix(".txt").read_text(encoding="utf-8")
        match = re.search(pattern, text, re.M | re.I)
        if match is None:
            raise ValueError(f"Reviewed passage missing: {key}/{field}/{pattern}")
        for model in models:
            add(key, provider, model, field, value, match.group(0))
            if len(rule) > 6:
                facts[-1].update(rule[6])
                if facts[-1].get("api_target") == "same_as_model":
                    facts[-1]["api_target"] = model
    unique = {(fact["provider"], fact["model_external_id"], fact["field"],
               json.dumps(fact["value"]), fact["source_key"]): fact for fact in facts}
    return list(unique.values())


def google_specs(text: str) -> list[tuple[str, Any, str]]:
    result: list[tuple[str, Any, str]] = []
    modalities = re.search(r"Supported data types\s+Inputs\s+([^\n]+)\nOutput\s+Text\b", text)
    if modalities:
        tokens = re.split(r"[,\s]+", modalities.group(1).casefold())
        tokens = ["file" if word == "pdf" else word for word in tokens if word != "and"]
        if set(tokens) <= {"text", "image", "video", "audio", "file"}:
            result.append(("input_modalities", [
                word for word in ("text", "image", "audio", "video", "file") if word in tokens
            ], modalities.group(0)))
        result.extend([
            ("output_modalities", ["text"], modalities.group(0)),
            ("model_type", "generative", modalities.group(0)),
        ])
    # Input limit is not automatically the unified context length. Long-decode
    # modes have conditional output limits: leave those to explicit review.
    limit = re.search(r"Output token limit\s+([\d,]+)(?=\n)", text)
    if limit:
        result.append(("max_output_tokens", int(limit.group(1).replace(",", "")), limit.group(0)))
    thinking = re.search(r"^Thinking\nSupported[^\n]*", text, re.M)
    if thinking:
        result.append(("capability", "reasoning", thinking.group(0)))
    for label, feature in {
        "Function calling": "tool_calling", "Structured outputs": "structured_output",
        "Caching": "prompt_caching", "Batch API": "batch",
    }.items():
        supported = re.search(r"^" + re.escape(label) + r"\nSupported(?=\n)", text, re.M)
        if supported:
            result.append(("offering_feature", feature, supported.group(0)))
    return result


def claude_specs(text: str) -> list[tuple[str, Any, str]]:
    result: list[tuple[str, Any, str]] = []
    # The page's own summary precedes every comparison table; never use another
    # model's column or the conditional Batch API 300K beta limit.
    limits = re.search(
        r"^Context window: ([\d.]+)([MK]) tokens · Max output: ([\d.]+)K tokens", text, re.M,
    )
    if limits:
        result.extend([
            ("context_window", int(Decimal(limits.group(1)) * (
                1000000 if limits.group(2) == "M" else 1000
            )), limits.group(0)),
            ("max_output_tokens", int(Decimal(limits.group(3)) * 1000), limits.group(0)),
        ])
    io = re.search(r"^\| Input → output\s*\| Text and images → text\s*\|", text, re.M)
    if io:
        result.extend([
            ("input_modalities", ["text", "image"], io.group(0)),
            ("output_modalities", ["text"], io.group(0)),
            ("model_type", "generative", io.group(0)),
        ])
    thinking = re.search(r"^\| \[Thinking\][^\n]+\| (?:Adaptive|Extended)[^\n]+", text, re.M)
    if thinking:
        result.append(("capability", "reasoning", thinking.group(0)))
    for label, feature in {"Batch API": "batch", "Cache read": "prompt_caching"}.items():
        row = re.search(r"^\| \[" + label + r"\][^\n]+\| (?:50%|\$)[^\n]+", text, re.M)
        if row:
            result.append(("offering_feature", feature, row.group(0)))
    return result


def apply_features(session: Any, importer: Any, facts: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for fact in facts:
        if fact["value"] not in set(OfferingFeatureType):
            raise ValueError("Unsupported offering feature")
        provider = session.scalar(select(Provider).where(Provider.slug == fact["provider"]))
        model = session.scalar(select(ModelVersion).where(
            ModelVersion.provider_id == provider.id,
            ModelVersion.external_id == fact["model_external_id"],
        ))
        offering = session.scalar(select(Offering).join(Channel).where(
            Offering.model_version_id == model.id,
            Offering.api_model_id == fact["api_target"],
            Channel.provider_id == provider.id, Channel.channel_type == "native",
        ))
        if offering is None:
            counts["feature_native_binding_missing"] += 1
            continue
        existing = session.scalar(select(OfferingFeature).where(
            OfferingFeature.offering_id == offering.id,
            OfferingFeature.feature_id == fact["value"],
        ))
        if existing is not None:
            counts["feature_unchanged" if existing.status == "supported"
                   else "feature_conflicts_preserved"] += 1
            continue
        source = importer.evidence_source(session, provider, fact, "official_documentation")
        session.add(OfferingFeature(
            offering_id=offering.id, source_id=source.id, feature_id=fact["value"],
            status="supported", basis="provider_declared", evidence_url=fact["source_url"],
            verified_at=importer.datetime.fromisoformat(fact["verified_at"]),
        ))
        key = hashlib.sha256(json.dumps([
            "official-round3-feature", offering.id, fact["value"], fact["source_url"],
        ]).encode()).hexdigest()
        session.add(ChangeEvent(
            idempotency_key=key, entity_type="offering", entity_id=offering.id,
            event_type="metadata_enriched", field_name=f"feature:{fact['value']}",
            previous_value={"value": None}, current_value={"value": "supported"},
            source_url=fact["source_url"], confidence="high",
        ))
        session.flush()
        counts["offering_features_added"] += 1
    return dict(counts)


def retain_evidence(session: Any, importer: Any, facts: list[dict[str, Any]]) -> int:
    count = 0
    for fact in facts:
        provider = session.scalar(select(Provider).where(Provider.slug == fact["provider"]))
        model = session.scalar(select(ModelVersion).where(
            ModelVersion.provider_id == provider.id,
            ModelVersion.external_id == fact["model_external_id"],
        ))
        field, value = fact["field"], fact["value"]
        name = f"capability:{value}" if field == "capability" else field
        if field == "offering_feature":
            offering = session.scalar(select(Offering).join(Channel).where(
                Offering.model_version_id == model.id,
                Offering.api_model_id == fact["api_target"],
                Channel.provider_id == provider.id, Channel.channel_type == "native",
            ))
            matches = offering is not None and session.scalar(select(OfferingFeature).where(
                OfferingFeature.offering_id == offering.id,
                OfferingFeature.feature_id == value, OfferingFeature.status == "supported",
            )) is not None
            if matches:
                name = f"offering_feature:{offering.id}:{value}"
        elif field == "api_model_id":
            matches = session.scalar(select(Offering).where(
                Offering.model_version_id == model.id, Offering.api_model_id == value,
            )) is not None
        elif field == "capability":
            matches = session.scalar(select(ModelCapability).where(
                ModelCapability.model_version_id == model.id,
                ModelCapability.capability_id == value,
            )) is not None
        else:
            matches = getattr(model, field) == value
        if not matches:
            continue
        source = importer.evidence_source(session, provider, fact, "official_documentation")
        if session.scalar(select(FieldEvidence).where(
            FieldEvidence.model_version_id == model.id,
            FieldEvidence.source_id == source.id, FieldEvidence.field_name == name,
        )) is None:
            session.add(FieldEvidence(
                model_version_id=model.id, source_id=source.id, field_name=name,
                raw_value=fact["quote"], normalized_value=json.dumps(value, ensure_ascii=False),
                source_location=fact["source_url"], parser_version="official-round3-v1",
                confidence="high", verified_at=importer.datetime.fromisoformat(fact["verified_at"]),
            ))
            session.flush()
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    importer = load_script("enrich_catalog")
    api_importer = load_script("cross_catalogs")
    facts = build_facts()
    importer.validate_snapshots(ROOT, facts)
    if args.apply:
        backup = Path("llm_hub.pre-official-round3-20261022.db")
        if not backup.exists():
            with sqlite3.connect("llm_hub.db") as source, sqlite3.connect(backup) as destination:
                source.backup(destination)
    with SessionLocal() as session:
        before = importer.audit(session)
        conflicts: list[dict[str, Any]] = []
        counts = importer.apply_facts(session, [
            fact for fact in facts if fact["field"] not in {"api_model_id", "offering_feature"}
        ], conflicts)
        counts.update(api_importer.apply_api_ids(session, [
            fact for fact in facts if fact["field"] == "api_model_id"
        ]))
        counts.update(apply_features(session, importer, [
            fact for fact in facts if fact["field"] == "offering_feature"
        ]))
        counts["corroborating_evidence_added"] = retain_evidence(session, importer, facts)
        after = importer.audit(session)
        if args.apply:
            session.commit()
        else:
            session.rollback()
    report = {"applied": args.apply, "counts": counts, "conflicts": conflicts,
              "before": before, "after": after}
    name = "official-round3-applied.json" if args.apply else "official-round3-preview.json"
    for filename, data in [(name, report), ("official-round3-facts.json", facts)]:
        (ROOT / filename).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    print(json.dumps({"facts": len(facts), "counts": counts,
                      "without_api": after["models_without_api_id"],
                      "without_capabilities": after["models_without_capabilities"]}))


if __name__ == "__main__":
    main()
