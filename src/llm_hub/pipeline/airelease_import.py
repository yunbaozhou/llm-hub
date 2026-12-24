from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.models import (
    Channel,
    FieldEvidence,
    LifecycleEvent,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    OfferingPriceTier,
    Provider,
    Source,
)

PROVIDER_MAP = {
    "anthropic": "anthropic",
    "deepseek": "deepseek",
    "google": "google",
    "meta": "meta",
    "mistral": "mistral-ai",
    "moonshot": "moonshot-ai",
    "nvidia": "nvidia",
    "openai": "openai",
    "qwen": "alibaba",
    "xai": "xai",
    "zai": "zhipu-ai",
}

FAMILY_RULES = {
    "anthropic": (("claude", "Claude"),),
    "deepseek": (("deepseek", "DeepSeek"),),
    "google": (("gemini", "Gemini"), ("gemma", "Gemma"), ("bard", "Bard")),
    "meta": (("llama", "Llama"), ("code llama", "Code Llama"), ("muse", "Muse")),
    "mistral-ai": (
        ("mistral", "Mistral"),
        ("mixtral", "Mixtral"),
        ("codestral", "Codestral"),
        ("devstral", "Devstral"),
        ("pixtral", "Pixtral"),
    ),
    "moonshot-ai": (("kimi", "Kimi"),),
    "nvidia": (("nemotron", "Nemotron"),),
    "openai": (("gpt", "GPT"), ("o1", "o-series"), ("o3", "o-series"), ("o4", "o-series")),
    "alibaba": (("qwen", "Qwen"), ("qwq", "QwQ")),
    "xai": (("grok", "Grok"),),
    "zhipu-ai": (("glm", "GLM"), ("chatglm", "ChatGLM")),
}

PRICE_FIELDS = {
    "input": "input_rate",
    "cached input": "cached_input_rate",
    "cache write": "cache_write_rate",
    "5 min cache write": "cache_write_5m_rate",
    "1 hr cache write": "cache_write_1h_rate",
    "output": "output_rate",
}


@dataclass(frozen=True)
class ParsedPriceTier:
    name: str
    rates: dict[str, Decimal | None]


@dataclass(frozen=True)
class ParsedModel:
    tracker_provider: str
    tracker_slug: str
    name: str
    release_date: date
    licensing: str | None
    context_window: int | None
    parameters_raw: str | None
    total_parameters: int | None
    description: str | None
    canonical_url: str
    pricing_source_url: str | None
    pricing_verified_at: datetime | None
    price_tiers: list[ParsedPriceTier]


@dataclass
class ImportStats:
    created: int = 0
    updated: int = 0
    prices: int = 0
    evidence: int = 0


def import_snapshot(session: Session, snapshot_root: Path) -> ImportStats:
    model_root = snapshot_root / "model"
    if not model_root.is_dir():
        raise ValueError(f"Model snapshot directory does not exist: {model_root}")

    paths = sorted(model_root.glob("*/*.md"))
    required_providers = {PROVIDER_MAP[path.parent.name] for path in paths}
    providers = {item.slug: item for item in session.scalars(select(Provider)).all()}
    missing = sorted(required_providers - providers.keys())
    if missing:
        raise ValueError(f"Seed providers before importing AI Release Tracker: {missing}")

    stats = ImportStats()
    for path in paths:
        parsed = parse_model_markdown(path.read_text(encoding="utf-8"), path)
        provider_slug = PROVIDER_MAP[parsed.tracker_provider]
        provider = providers[provider_slug]
        source = _source(session, provider, parsed)
        version, created = _version(session, provider, parsed)
        _apply_model(version, parsed)
        _evidence(session, version, source, parsed, stats)
        if parsed.price_tiers:
            offering = _existing_offering(session, provider, version)
            if offering is not None:
                price_source = _pricing_source(session, provider, parsed)
                _pricing(session, offering, price_source, parsed)
                stats.prices += 1
        if created:
            stats.created += 1
        else:
            stats.updated += 1

    session.commit()
    return stats


def parse_model_markdown(markdown: str, path: Path) -> ParsedModel:
    facts = _facts(markdown)
    tracker_provider = path.parent.name
    if tracker_provider not in PROVIDER_MAP:
        raise ValueError(f"Unsupported tracker provider: {tracker_provider}")
    name = facts.get("Model") or _heading(markdown)
    release_date = _date(facts["Release date"])
    canonical_url = _match(markdown, r"Canonical page:\s*(https?://\S+)") or (
        f"https://aireleasetracker.com/model/{tracker_provider}/{path.stem}"
    )
    parameters_raw = facts.get("Parameters")
    pricing_source_url = _match(
        markdown,
        r"Verified\s+.+?\s+against the first-party source:\s*(https?://\S+)",
    )
    verified_raw = _match(markdown, r"Verified\s+(.+?)\s+against the first-party source:")
    return ParsedModel(
        tracker_provider=tracker_provider,
        tracker_slug=path.stem,
        name=name,
        release_date=release_date,
        licensing=facts.get("Licensing"),
        context_window=_scaled_integer(facts.get("Context window")),
        parameters_raw=parameters_raw,
        total_parameters=_single_parameter_count(parameters_raw),
        description=_section(markdown, f"About {name}"),
        canonical_url=canonical_url,
        pricing_source_url=pricing_source_url,
        pricing_verified_at=_verified_datetime(verified_raw),
        price_tiers=_price_tiers(markdown),
    )


def _facts(markdown: str) -> dict[str, str]:
    section = _raw_section(markdown, "Facts")
    facts: dict[str, str] = {}
    for line in section.splitlines():
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) == 2 and columns[0] not in {"Field", "---"}:
            facts[columns[0]] = columns[1]
    return facts


def _price_tiers(markdown: str) -> list[ParsedPriceTier]:
    section = _raw_section(markdown, "API pricing")
    table = [line for line in section.splitlines() if line.strip().startswith("|")]
    if len(table) < 3:
        return []
    headers = [item.strip().lower() for item in table[0].strip().strip("|").split("|")]
    tiers: list[ParsedPriceTier] = []
    for line in table[2:]:
        values = [item.strip() for item in line.strip().strip("|").split("|")]
        if len(values) != len(headers):
            continue
        rates = {
            field_name: _decimal_rate(values[index])
            for index, header in enumerate(headers)
            if (field_name := PRICE_FIELDS.get(header))
        }
        tiers.append(ParsedPriceTier(name=values[0], rates=rates))
    return tiers


def _source(session: Session, provider: Provider, parsed: ParsedModel) -> Source:
    slug = f"airelease-{provider.slug}-{_slug(parsed.tracker_slug)}"[:180]
    source = session.scalar(select(Source).where(Source.slug == slug))
    if source is None:
        source = Source(
            provider_id=provider.id,
            slug=slug,
            name=f"AI Release Tracker: {parsed.name}",
            source_type="third_party_catalog",
            url=parsed.canonical_url,
            official_domains=["aireleasetracker.com"],
            adapter="airelease_snapshot",
            schedule_minutes=1440,
            priority=10,
            enabled=False,
            last_success_at=datetime(2026, 10, 20, tzinfo=UTC),
        )
        session.add(source)
        session.flush()
    return source


def _pricing_source(session: Session, provider: Provider, parsed: ParsedModel) -> Source:
    if not parsed.pricing_source_url:
        return _source(session, provider, parsed)
    slug = f"airelease-price-{provider.slug}-{_slug(parsed.tracker_slug)}"[:180]
    source = session.scalar(select(Source).where(Source.slug == slug))
    if source is None:
        hostname = (urlsplit(parsed.pricing_source_url).hostname or "").lower()
        source = Source(
            provider_id=provider.id,
            slug=slug,
            name=f"Pricing source via AI Release Tracker: {parsed.name}",
            source_type="pricing",
            url=parsed.pricing_source_url,
            official_domains=[hostname] if hostname else [],
            adapter="airelease_snapshot_pricing",
            schedule_minutes=1440,
            priority=10,
            enabled=False,
            last_success_at=parsed.pricing_verified_at,
        )
        session.add(source)
        session.flush()
    return source


def _version(
    session: Session, provider: Provider, parsed: ParsedModel
) -> tuple[ModelVersion, bool]:
    versions = session.scalars(
        select(ModelVersion).where(ModelVersion.provider_id == provider.id)
    ).all()
    by_external_id = {item.external_id: item for item in versions}
    by_name = {_normalized(item.display_name): item for item in versions}
    version = by_external_id.get(parsed.tracker_slug) or by_name.get(_normalized(parsed.name))
    if version is not None:
        return version, False

    family = _family(session, provider, parsed.name)
    first_seen = datetime.combine(parsed.release_date, datetime.min.time(), tzinfo=UTC)
    version = ModelVersion(
        provider_id=provider.id,
        family_id=family.id,
        external_id=parsed.tracker_slug,
        slug=_unique_version_slug(session, provider.slug, parsed.tracker_slug),
        display_name=parsed.name,
        version_name=parsed.name,
        description=parsed.description,
        release_date=parsed.release_date,
        first_seen_at=first_seen,
        verified_at=datetime(2026, 10, 20, tzinfo=UTC),
        lifecycle_status="unknown",
        model_type="unknown",
        context_window=parsed.context_window,
        max_output_tokens=None,
        total_parameters=parsed.total_parameters,
        active_parameters=None,
        input_modalities=None,
        output_modalities=None,
        weight_access=_weight_access(parsed.licensing),
        license_name=parsed.licensing,
        use_cases=[],
        confidence="medium",
    )
    session.add(version)
    session.flush()
    session.add(
        LifecycleEvent(
            model_version_id=version.id,
            previous_status=None,
            current_status="unknown",
            effective_at=first_seen,
            discovered_at=datetime(2026, 10, 20, tzinfo=UTC),
            source_url=parsed.canonical_url,
        )
    )
    return version, True


def _apply_model(version: ModelVersion, parsed: ParsedModel) -> None:
    version.display_name = parsed.name
    version.version_name = parsed.name
    version.description = parsed.description or version.description
    version.release_date = parsed.release_date
    version.verified_at = datetime(2026, 10, 20, tzinfo=UTC)
    version.context_window = parsed.context_window or version.context_window
    version.total_parameters = parsed.total_parameters or version.total_parameters
    version.weight_access = _weight_access(parsed.licensing)
    version.license_name = parsed.licensing or version.license_name
    version.confidence = "medium"


def _family(session: Session, provider: Provider, model_name: str) -> ModelFamily:
    lowered = model_name.lower()
    family_name = next(
        (
            family
            for prefix, family in FAMILY_RULES.get(provider.slug, ())
            if lowered.startswith(prefix)
        ),
        provider.name,
    )
    family_slug = _slug(family_name)
    family = session.scalar(
        select(ModelFamily).where(
            ModelFamily.provider_id == provider.id,
            ModelFamily.slug == family_slug,
        )
    )
    if family is None:
        family = ModelFamily(
            provider_id=provider.id,
            slug=family_slug,
            name=family_name,
            description=f"{family_name} model family from {provider.name}.",
        )
        session.add(family)
        session.flush()
    return family


def _existing_offering(
    session: Session,
    provider: Provider,
    version: ModelVersion,
) -> Offering | None:
    channel = session.scalar(
        select(Channel).where(
            Channel.provider_id == provider.id,
            Channel.channel_type == "native",
        )
    )
    if channel is None:
        raise ValueError(f"Native channel is missing for provider {provider.slug}")
    offerings = session.scalars(
        select(Offering).where(
            Offering.model_version_id == version.id,
            Offering.channel_id == channel.id,
        )
    ).all()
    return offerings[0] if len(offerings) == 1 else None


def _pricing(
    session: Session,
    offering: Offering,
    source: Source,
    parsed: ParsedModel,
) -> None:
    verified_at = parsed.pricing_verified_at or datetime(2026, 10, 20, tzinfo=UTC)
    schedule = session.scalar(
        select(OfferingPriceSchedule).where(
            OfferingPriceSchedule.offering_id == offering.id,
            OfferingPriceSchedule.source_id == source.id,
        )
    )
    if schedule is None:
        schedule = session.scalar(
            select(OfferingPriceSchedule)
            .join(Source)
            .where(
                OfferingPriceSchedule.offering_id == offering.id,
                Source.adapter == "airelease_snapshot",
            )
        )
        if schedule is not None:
            schedule.source_id = source.id
    if schedule is None:
        schedule = OfferingPriceSchedule(
            offering_id=offering.id,
            source_id=source.id,
            currency="USD",
            unit_tokens=1_000_000,
            effective_from=verified_at,
            effective_to=None,
            verified_at=verified_at,
        )
        session.add(schedule)
        session.flush()
    else:
        schedule.verified_at = verified_at
        schedule.tiers.clear()
        session.flush()
    for position, parsed_tier in enumerate(parsed.price_tiers):
        schedule.tiers.append(
            OfferingPriceTier(
                position=position,
                name=parsed_tier.name,
                conditions={"description": parsed_tier.name},
                **parsed_tier.rates,
            )
        )


def _evidence(
    session: Session,
    version: ModelVersion,
    source: Source,
    parsed: ParsedModel,
    stats: ImportStats,
) -> None:
    values: dict[str, tuple[object | None, object | None]] = {
        "display_name": (parsed.name, parsed.name),
        "release_date": (parsed.release_date.isoformat(), parsed.release_date.isoformat()),
        "context_window": (parsed.context_window, parsed.context_window),
        "parameters": (parsed.parameters_raw, parsed.total_parameters),
        "weight_access": (parsed.licensing, _weight_access(parsed.licensing)),
        "description": (parsed.description, parsed.description),
    }
    for field_name, (raw_value, normalized_value) in values.items():
        if raw_value is None:
            continue
        evidence = session.scalar(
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
                parser_version="airelease-snapshot-v1",
                confidence="medium",
            )
            session.add(evidence)
            stats.evidence += 1
        evidence.raw_value = _json(raw_value)
        evidence.normalized_value = _json(normalized_value)
        evidence.source_location = parsed.canonical_url
        evidence.verified_at = datetime(2026, 10, 20, tzinfo=UTC)


def _raw_section(markdown: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\s*$\n(.*?)(?=^## |\Z)",
        markdown,
        flags=re.MULTILINE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def _section(markdown: str, heading: str) -> str | None:
    value = _raw_section(markdown, heading)
    value = value.split("\n\n---", 1)[0].strip()
    return value or None


def _heading(markdown: str) -> str:
    match = re.search(r"^# (.+)$", markdown, flags=re.MULTILINE)
    if not match:
        raise ValueError("Model page has no heading")
    return match.group(1).strip()


def _date(value: str) -> date:
    normalized = value.split(", ", 1)[-1]
    return datetime.strptime(normalized, "%b %d %Y").date()


def _verified_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, "%B %d, %Y").replace(tzinfo=UTC)


def _scaled_integer(value: str | None) -> int | None:
    if not value or "/" in value or value.startswith(">"):
        return None
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([kKmMbBtT]?)", value.strip())
    if not match:
        return None
    multiplier = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "t": 1_000_000_000_000}
    return int(Decimal(match.group(1)) * multiplier[match.group(2).lower()])


def _single_parameter_count(value: str | None) -> int | None:
    return _scaled_integer(value)


def _decimal_rate(value: str) -> Decimal | None:
    normalized = value.strip().replace("$", "").replace(",", "")
    if normalized in {"", "—", "-"}:
        return None
    try:
        return Decimal(normalized)
    except InvalidOperation:
        return None


def _weight_access(licensing: str | None) -> str:
    return {"Open Weight": "open", "Closed": "closed"}.get(licensing or "", "unknown")


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value).lower())


def _slug(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-") or "model"


def _unique_version_slug(session: Session, provider_slug: str, tracker_slug: str) -> str:
    base = f"{provider_slug}-{_slug(tracker_slug)}"[:180]
    candidate = base
    suffix = 2
    while session.scalar(select(ModelVersion.id).where(ModelVersion.slug == candidate)):
        candidate = f"{base[:176]}-{suffix}"
        suffix += 1
    return candidate


def _match(markdown: str, pattern: str) -> str | None:
    match = re.search(pattern, markdown)
    return match.group(1).strip() if match else None


def _json(value: object | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str)
