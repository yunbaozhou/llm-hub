"""Model intelligence: profiles, the strengths index, recommendations and comparisons.

This is the read model behind the public strengths API, the MCP server and the
web pages. It never invents a score: models are ordered by how many requested
strengths they evidence and by how strong that evidence is.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from llm_hub.catalog import briefs, engine, exporters, history, recorded
from llm_hub.catalog.lifecycle import load_lifecycle_files
from llm_hub.catalog.measurements import load_measurement_files
from llm_hub.catalog.provider_metadata import provider_logo_url
from llm_hub.domain.strengths import (
    AGENT_ROLES,
    BASIS_LABELS,
    BASIS_WEIGHT,
    BENCHMARKS,
    CLIFF_TEXT,
    COST_NOTE_TEXT,
    DIMENSIONS,
    FEATURE_TEXT,
    GENERAL_INDEX,
    GROUPS,
    INPUT_TEXT,
    MATCH_TEXT,
    MIGRATION_TEXT,
    PRIORITY_TEXT,
    REASON_TEXT,
    REVIEW_TEXT,
    ROUTE_TEXT,
    TASK_KEYWORDS,
    VERDICT_TEXT,
    interpret_task,
)
from llm_hub.models import (
    BenchmarkResult,
    ModelStrength,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
)

FRESH_DAYS = 180
STALE_DAYS = 365
DEFAULT_STATUSES = ("active", "preview")  # deprecated and retired models are never suggested
MAX_COMPARE = 4


def _text(en: str | None, zh: str | None, lang: str) -> str | None:
    return (zh or en) if lang == "zh" else (en or zh)


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def freshness(verified_at: datetime | None, now: datetime | None = None) -> dict[str, Any]:
    """How recently a record was checked against its sources."""
    if verified_at is None:
        return {"verified_at": None, "age_days": None, "state": "unverified"}
    if verified_at.tzinfo is None:
        verified_at = verified_at.replace(tzinfo=UTC)
    age = ((now or datetime.now(UTC)) - verified_at).days
    state = "fresh" if age <= FRESH_DAYS else "aging" if age <= STALE_DAYS else "stale"
    return {"verified_at": verified_at, "age_days": max(age, 0), "state": state}


def serialize_strength(item: ModelStrength, lang: str) -> dict[str, Any]:
    dimension = DIMENSIONS.get(item.dimension_id)
    return {
        "dimension": item.dimension_id,
        "label": dimension.label(lang) if dimension else item.dimension_id,
        "group": dimension.group if dimension else "quality",
        "basis": item.basis,
        "basis_label": BASIS_LABELS.get(item.basis, {}).get(lang, item.basis),
        "summary": _text(item.summary_en, item.summary_zh, lang),
        "evidence_url": item.evidence_url,
        "source_name": item.source_name,
        "verified_at": item.verified_at,
    }


def sorted_strengths(version: ModelVersion) -> list[ModelStrength]:
    order = list(DIMENSIONS)
    return sorted(
        version.strengths,
        key=lambda item: (
            -BASIS_WEIGHT.get(item.basis, 0),
            order.index(item.dimension_id) if item.dimension_id in order else len(order),
        ),
    )


def strength_briefs(version: ModelVersion, lang: str = "en") -> list[dict[str, Any]]:
    """One entry per dimension, keeping the strongest basis."""
    best: dict[str, ModelStrength] = {}
    for item in sorted_strengths(version):
        best.setdefault(item.dimension_id, item)
    return [
        {
            "dimension": item.dimension_id,
            "label": DIMENSIONS[item.dimension_id].label(lang)
            if item.dimension_id in DIMENSIONS
            else item.dimension_id,
            "basis": item.basis,
        }
        for item in best.values()
    ]


def serialize_benchmark(item: BenchmarkResult, lang: str) -> dict[str, Any]:
    benchmark = BENCHMARKS.get(item.benchmark_id)
    return {
        "benchmark": item.benchmark_id,
        "name": benchmark.name if benchmark else item.benchmark_id,
        "dimension": benchmark.dimension if benchmark else None,
        "score": _number(item.score),
        "unit": benchmark.unit if benchmark else None,
        # task, preference or usage: what kind of number the score is.
        "method": benchmark.method if benchmark else None,
        "setting": item.setting or None,
        "reported_by": item.reported_by,
        "evidence_url": item.evidence_url,
        "source_name": item.source_name,
        "published_at": item.published_at,
    }


def headline_price(version: ModelVersion) -> dict[str, Any] | None:
    """The first tier of the most recently verified price schedule."""
    schedules = [
        schedule for offering in version.offerings for schedule in offering.price_schedules
    ]
    if not schedules:
        return None
    schedule = max(schedules, key=lambda item: item.verified_at)
    tiers = sorted(schedule.tiers, key=lambda item: item.position)
    if not tiers:
        return None
    first = tiers[0]
    return {
        "currency": schedule.currency,
        "unit_tokens": schedule.unit_tokens,
        "input": _number(first.input_rate),
        "cached_input": _number(first.cached_input_rate),
        "output": _number(first.output_rate),
        "tier": first.name,
        "tier_count": len(tiers),
        "tiers": [
            {
                "name": tier.name,
                "conditions": tier.conditions or {},
                "input": _number(tier.input_rate),
                "cached_input": _number(tier.cached_input_rate),
                "output": _number(tier.output_rate),
            }
            for tier in tiers
        ],
        "source_url": schedule.source.url,
        "verified_at": schedule.verified_at,
    }


def serialize_profile(version: ModelVersion, lang: str = "en") -> dict[str, Any]:
    provider = version.provider
    features = sorted(
        {
            feature.feature_id
            for offering in version.offerings
            for feature in offering.features
            if feature.status != "unsupported"
        }
    )
    return {
        "id": version.id,
        "slug": version.slug,
        "name": version.display_name,
        "provider": {
            "slug": provider.slug,
            "name": provider.name,
            "logo_url": provider_logo_url(provider.slug, provider.website_url),
        },
        "family": version.family.name,
        "summary": _text(version.description, version.summary_zh, lang),
        "release_date": version.release_date,
        "lifecycle": {
            "status": version.lifecycle_status,
            "deprecated_at": version.deprecated_at,
            "retirement_at": version.retirement_at,
            "replaced_by": version.replaced_by,
        },
        "call": [
            {
                "channel": offering.channel.slug,
                "channel_name": offering.channel.name,
                "channel_type": offering.channel.channel_type,
                "api_model_id": offering.api_model_id,
                "id_type": offering.id_type,
                "status": offering.status,
            }
            for offering in sorted(
                version.offerings,
                key=lambda item: (item.channel.channel_type != "native", item.id_type != "fixed"),
            )
        ],
        "limits": {
            "context_window": version.context_window,
            "max_output_tokens": version.max_output_tokens,
        },
        "modalities": {
            "input": version.input_modalities,
            "output": version.output_modalities,
        },
        "capabilities": sorted(
            item.capability_id for item in version.capabilities if item.status != "unsupported"
        ),
        "features": features,
        "pricing": headline_price(version),
        "strengths": [serialize_strength(item, lang) for item in sorted_strengths(version)],
        "benchmarks": [
            serialize_benchmark(item, lang)
            for item in sorted(
                version.benchmark_results, key=lambda item: (item.benchmark_id, -item.score)
            )
        ],
        "distribution": {
            "weight_access": version.weight_access,
            "license_name": version.license_name,
            "total_parameters": version.total_parameters,
            "active_parameters": version.active_parameters,
        },
        "freshness": freshness(version.verified_at),
        "links": {
            "html": f"/models/{version.slug}",
            "profile": f"/v1/models/{version.slug}/profile",
            "evidence": f"/v1/model-versions/{version.slug}",
        },
    }


class IntelService:
    def __init__(self, session: Session):
        self.session = session

    def _versions(self) -> list[ModelVersion]:
        statement = (
            select(ModelVersion)
            .where(ModelVersion.is_active.is_(True))
            .options(
                selectinload(ModelVersion.provider),
                selectinload(ModelVersion.family),
                selectinload(ModelVersion.capabilities),
                selectinload(ModelVersion.offerings).selectinload(Offering.channel),
                selectinload(ModelVersion.offerings).selectinload(Offering.features),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.tiers),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.source),
            )
        )
        return list(self.session.scalars(statement).unique().all())

    def catalog(self) -> dict[str, Any]:
        """The whole catalog as one document: what the decision engine and static site read."""
        versions = sorted(self._versions(), key=_recency, reverse=True)
        now = datetime.now(UTC)
        return {
            "generated_at": now.isoformat(timespec="seconds"),
            "today": now.date().isoformat(),
            "license": "Data compiled from the linked sources; see each evidence_url.",
            "attribution": [
                {
                    "data": "independent measurements",
                    **source,
                    "retrieved_at": document["retrieved_at"],
                }
                for document in load_measurement_files()
                for source in [document["source"], *document.get("external_sources", {}).values()]
            ],
            **catalog_vocabulary(),
            # Each provider's own page of deprecations and migration advice.
            "lifecycle_sources": lifecycle_sources(),
            # Recent recorded changes (price, status, retirement, replacement, context,
            # arrivals), newest first: what ``review`` reads to say what changed for a model.
            "changes": history.recent(recorded.events(self.session), now.date().isoformat()),
            "models": [catalog_entry(version) for version in versions],
        }

    def find(self, identifier: str) -> ModelVersion | None:
        """Resolve a catalog id, slug or API model id to one version."""
        for version in self._versions():
            if identifier in (version.id, version.slug):
                return version
        lowered = identifier.lower()
        matches = [
            version
            for version in self._versions()
            if any(offering.api_model_id.lower() == lowered for offering in version.offerings)
            or version.display_name.lower() == lowered
        ]
        return max(matches, key=_recency) if matches else None

    def profile(self, identifier: str, lang: str = "en") -> dict[str, Any] | None:
        version = self.find(identifier)
        return serialize_profile(version, lang) if version else None

    def strengths_index(self, lang: str = "en") -> dict[str, Any]:
        counts: dict[str, int] = {}
        for version in self._versions():
            for dimension in {item.dimension_id for item in version.strengths}:
                counts[dimension] = counts.get(dimension, 0) + 1
        return {
            "bases": [
                {"id": basis, "label": labels[lang], "weight": BASIS_WEIGHT[basis]}
                for basis, labels in BASIS_LABELS.items()
            ],
            "groups": [{"id": key, "label": value[lang]} for key, value in GROUPS.items()],
            "dimensions": [
                {
                    "id": dimension.id,
                    "group": dimension.group,
                    "label": dimension.label(lang),
                    "description": dimension.description(lang),
                    "model_count": counts.get(dimension.id, 0),
                }
                for dimension in DIMENSIONS.values()
            ],
            "benchmarks": [
                {
                    "id": benchmark.id,
                    "name": benchmark.name,
                    "dimension": benchmark.dimension,
                    "unit": benchmark.unit,
                    "publisher": benchmark.publisher,
                    "url": benchmark.url,
                    "description": benchmark.description(lang),
                    "method": benchmark.method,
                    "higher_is_better": benchmark.higher_is_better,
                }
                for benchmark in BENCHMARKS.values()
            ],
        }

    def recommend(
        self,
        *,
        strengths: list[str] | None = None,
        task: str | None = None,
        provider: str | None = None,
        min_context: int | None = None,
        input_modalities: list[str] | None = None,
        features: list[str] | None = None,
        open_weights: bool | None = None,
        max_input_price: float | None = None,
        include_stale: bool = False,
        limit: int = 5,
        lang: str = "en",
    ) -> dict[str, Any]:
        interpreted = interpret_task(task) if task else []
        wanted = list(dict.fromkeys([*(strengths or []), *interpreted]))
        candidates = []
        for version in self._versions():
            if version.lifecycle_status not in DEFAULT_STATUSES:
                continue
            state = freshness(version.verified_at)["state"]
            if not include_stale and state in {"stale", "unverified"}:
                continue
            if provider and version.provider.slug != provider:
                continue
            if min_context and (version.context_window or 0) < min_context:
                continue
            if input_modalities and not set(input_modalities) <= set(
                version.input_modalities or []
            ):
                continue
            if features:
                supported = {
                    feature.feature_id
                    for offering in version.offerings
                    for feature in offering.features
                    if feature.status != "unsupported"
                }
                if not set(features) <= supported:
                    continue
            if open_weights is not None and (version.weight_access == "open") != open_weights:
                continue
            price = headline_price(version)
            if max_input_price is not None and (
                not price
                or price["currency"] != "USD"
                or price["input"] is None
                or price["input"] > max_input_price
            ):
                continue
            best: dict[str, ModelStrength] = {}
            for item in sorted_strengths(version):
                best.setdefault(item.dimension_id, item)
            matched = [best[dimension] for dimension in wanted if dimension in best]
            if wanted and not matched:
                continue
            candidates.append((version, matched, price))

        def rank(entry: tuple[ModelVersion, list[ModelStrength], Any]) -> tuple[Any, ...]:
            version, matched, _ = entry
            # Scores are only comparable within one benchmark, so the tie-break reads
            # independent general-intelligence results and nothing else.
            top_score = max(
                (
                    float(item.score)
                    for item in version.benchmark_results
                    if item.reported_by == "independent"
                    and item.benchmark_id in BENCHMARKS
                    and BENCHMARKS[item.benchmark_id].dimension == "overall_intelligence"
                ),
                default=0.0,
            )
            return (
                -len(matched),
                -sum(BASIS_WEIGHT.get(item.basis, 0) for item in matched),
                -top_score if not wanted or "overall_intelligence" in wanted else 0,
                -_recency(version)[0],
                version.display_name,
            )

        candidates.sort(key=rank)
        data = []
        for position, (version, matched, price) in enumerate(candidates[:limit], start=1):
            native = next(
                (item for item in version.offerings if item.channel.channel_type == "native"),
                version.offerings[0] if version.offerings else None,
            )
            data.append(
                {
                    "rank": position,
                    "id": version.id,
                    "slug": version.slug,
                    "name": version.display_name,
                    "provider": {
                        "slug": version.provider.slug,
                        "name": version.provider.name,
                        "logo_url": provider_logo_url(
                            version.provider.slug, version.provider.website_url
                        ),
                    },
                    "api_model_id": native.api_model_id if native else None,
                    "summary": _text(version.description, version.summary_zh, lang),
                    "matched": [serialize_strength(item, lang) for item in matched],
                    "missing": [
                        dimension
                        for dimension in wanted
                        if dimension not in {item.dimension_id for item in matched}
                    ],
                    "other_strengths": [
                        brief
                        for brief in strength_briefs(version, lang)
                        if brief["dimension"] not in wanted
                    ],
                    "limits": {
                        "context_window": version.context_window,
                        "max_output_tokens": version.max_output_tokens,
                    },
                    "pricing": _price_brief(price),
                    "freshness": freshness(version.verified_at),
                    "links": {
                        "html": f"/models/{version.slug}",
                        "profile": f"/v1/models/{version.slug}/profile",
                    },
                }
            )
        return {
            "query": {
                "strengths": wanted,
                "task": task,
                "interpreted_from_task": interpreted,
                "filters": {
                    "provider": provider,
                    "min_context": min_context,
                    "input_modalities": input_modalities or [],
                    "features": features or [],
                    "open_weights": open_weights,
                    "max_input_price": max_input_price,
                    "include_stale": include_stale,
                },
            },
            "method": (
                "Ordered by the number of requested strengths with evidence, then by evidence "
                "weight (benchmark 3, vendor-stated 2, derived 1), then by most recent release "
                "or verification. No proprietary score is applied."
            ),
            "total_matches": len(candidates),
            "data": data,
        }

    def compare(self, identifiers: list[str], lang: str = "en") -> dict[str, Any]:
        profiles = []
        missing = []
        for identifier in identifiers[:MAX_COMPARE]:
            version = self.find(identifier)
            if version:
                profiles.append(serialize_profile(version, lang))
            else:
                missing.append(identifier)
        dimensions = [
            dimension
            for dimension in DIMENSIONS
            if any(
                strength["dimension"] == dimension
                for profile in profiles
                for strength in profile["strengths"]
            )
        ]
        matrix = []
        for dimension in dimensions:
            row: dict[str, Any] = {
                "dimension": dimension,
                "label": DIMENSIONS[dimension].label(lang),
                "models": {},
            }
            for profile in profiles:
                claims = [
                    strength
                    for strength in profile["strengths"]
                    if strength["dimension"] == dimension
                ]
                row["models"][profile["slug"]] = (
                    {
                        "basis": claims[0]["basis"],
                        "basis_label": claims[0]["basis_label"],
                        "summary": claims[0]["summary"],
                        "evidence_url": claims[0]["evidence_url"],
                    }
                    if claims
                    else None
                )
            matrix.append(row)
        return {"models": profiles, "strength_matrix": matrix, "not_found": missing}

    def search(
        self,
        *,
        q: str | None = None,
        provider: str | None = None,
        strength: str | None = None,
        include_stale: bool = True,
        limit: int = 10,
        lang: str = "en",
    ) -> list[dict[str, Any]]:
        statement = select(ModelVersion.id).where(ModelVersion.is_active.is_(True))
        if q:
            pattern = f"%{q.strip()}%"
            statement = statement.where(
                or_(
                    ModelVersion.display_name.ilike(pattern),
                    ModelVersion.external_id.ilike(pattern),
                    ModelVersion.offerings.any(Offering.api_model_id.ilike(pattern)),
                )
            )
        ids = set(self.session.scalars(statement).all())
        rows = []
        for version in sorted(self._versions(), key=_recency, reverse=True):
            if version.id not in ids:
                continue
            if provider and version.provider.slug != provider:
                continue
            if strength and strength not in {item.dimension_id for item in version.strengths}:
                continue
            if not include_stale and is_archived(version):
                continue
            rows.append(card(version, lang))
            if len(rows) >= limit:
                break
        return rows


def _day(value: datetime | Any | None) -> str | None:
    return value.isoformat()[:10] if value else None


def catalog_entry(version: ModelVersion) -> dict[str, Any]:
    """One model as the decision engine reads it: flat, language-neutral, with evidence."""
    price = headline_price(version)
    offerings = sorted(
        version.offerings,
        key=lambda item: (item.channel.channel_type != "native", item.id_type != "fixed"),
    )
    index_scores = [
        float(item.score)
        for item in version.benchmark_results
        if item.reported_by == "independent"
        and item.benchmark_id in BENCHMARKS
        and BENCHMARKS[item.benchmark_id].dimension == "overall_intelligence"
    ]
    return {
        "id": offerings[0].api_model_id if offerings else version.slug,
        "slug": version.slug,
        "name": version.display_name,
        "provider": version.provider.slug,
        "provider_name": version.provider.name,
        "logo": provider_logo_url(version.provider.slug, version.provider.website_url),
        "family": version.family.name,
        "summary": {"en": version.description, "zh": version.summary_zh or version.description},
        "status": version.lifecycle_status,
        "archived": is_archived(version),
        "fresh": freshness(version.verified_at)["state"],
        "verified": _day(version.verified_at),
        "released": _day(version.release_date),
        "deprecated": _day(version.deprecated_at),
        "retires": _day(version.retirement_at),
        "replaced_by": version.replaced_by,
        "context": version.context_window,
        "max_output": version.max_output_tokens,
        "inputs": version.input_modalities,
        "features": sorted(
            {
                feature.feature_id
                for offering in version.offerings
                for feature in offering.features
                if feature.status != "unsupported"
            }
        ),
        "capabilities": sorted(
            item.capability_id for item in version.capabilities if item.status != "unsupported"
        ),
        "weights": version.weight_access,
        "license": version.license_name,
        "price": {
            "currency": price["currency"],
            "tiers": [
                {
                    "name": tier["name"],
                    "conditions": tier["conditions"],
                    "input": tier["input"],
                    "cached": tier["cached_input"],
                    "output": tier["output"],
                }
                for tier in price["tiers"]
            ],
            "source": price["source_url"],
            "verified": _day(price["verified_at"]),
        }
        if price
        else None,
        "strengths": [
            {
                "dimension": item.dimension_id,
                "basis": item.basis,
                "summary": {"en": item.summary_en, "zh": item.summary_zh},
                "evidence_url": item.evidence_url,
                "source_name": item.source_name,
            }
            for item in sorted_strengths(version)
        ],
        "benchmarks": [
            {
                "id": item.benchmark_id,
                "name": BENCHMARKS[item.benchmark_id].name
                if item.benchmark_id in BENCHMARKS
                else item.benchmark_id,
                "score": float(item.score),
                "setting": item.setting or None,
                "reported_by": item.reported_by,
                "evidence_url": item.evidence_url,
            }
            for item in sorted(
                version.benchmark_results, key=lambda item: (item.benchmark_id, -item.score)
            )
        ],
        "index": max(index_scores) if index_scores else None,
        "call": [
            {
                "channel": offering.channel.slug,
                "channel_name": offering.channel.name,
                "channel_type": offering.channel.channel_type,
                "id": offering.api_model_id,
                "id_type": offering.id_type,
            }
            for offering in offerings
        ],
    }


# Every sentence a client needs to explain an engine result, in both languages.
TEXTS: dict[str, Any] = {
    "reasons": REASON_TEXT,
    "cost_notes": COST_NOTE_TEXT,
    "verdicts": VERDICT_TEXT,
    "route": ROUTE_TEXT,
    "review": REVIEW_TEXT,
    "cliffs": CLIFF_TEXT,
    "migration": MIGRATION_TEXT,
    "matched": MATCH_TEXT,
    "inputs": INPUT_TEXT,
    "features": FEATURE_TEXT,
}
DIMENSION_LABELS = {item.id: {"en": item.en, "zh": item.zh} for item in DIMENSIONS.values()}


def catalog_vocabulary() -> dict[str, Any]:
    """Labels and rule texts shared by every client of the decision engine."""
    return {
        "dimensions": [
            {
                "id": item.id,
                "group": item.group,
                "label": {"en": item.en, "zh": item.zh},
                "description": {"en": item.description_en, "zh": item.description_zh},
            }
            for item in DIMENSIONS.values()
        ],
        "groups": [{"id": key, "label": value} for key, value in GROUPS.items()],
        "bases": [
            {"id": key, "label": value, "weight": BASIS_WEIGHT[key]}
            for key, value in BASIS_LABELS.items()
        ],
        "priorities": [{"id": key, **value} for key, value in PRIORITY_TEXT.items()],
        "roles": [
            {
                "id": role.id,
                "label": {"en": role.en, "zh": role.zh},
                "description": {"en": role.description_en, "zh": role.description_zh},
                "strengths": list(role.strengths),
                "priority": role.priority,
            }
            for role in AGENT_ROLES.values()
        ],
        "benchmarks": [
            {
                "id": item.id,
                "name": item.name,
                "dimension": item.dimension,
                "unit": item.unit,
                "publisher": item.publisher,
                "url": item.url,
                "description": {"en": item.description_en, "zh": item.description_zh},
                # task, preference or usage: what kind of number the score is.
                "method": item.method,
            }
            for item in BENCHMARKS.values()
        ],
        "general_index": GENERAL_INDEX,
        # Free-text task -> strength ids, in taxonomy order (see engine.interpret_task).
        "task_keywords": {
            dimension: list(TASK_KEYWORDS[dimension])
            for dimension in DIMENSIONS
            if dimension in TASK_KEYWORDS
        },
        "texts": TEXTS,
        "reference_workload": engine.REFERENCE_WORKLOAD,
        "reference_rates": engine.REFERENCE_RATES,
    }


def explain(reasons: list[dict[str, Any]], lang: str) -> list[str]:
    """Render reason codes as sentences."""

    def tidy(value: Any) -> Any:
        return int(value) if isinstance(value, float) and value.is_integer() else value

    return [
        REASON_TEXT[reason["code"]][lang].format(
            **{key: tidy(value) for key, value in reason.items()}
        )
        for reason in reasons
    ]


def cliff_messages(cliffs: list[dict[str, Any]], lang: str) -> list[str]:
    """Render ``engine.price_cliffs`` output as sentences."""
    return briefs.cliff_messages(cliffs, TEXTS, lang)


def localize_check(result: dict[str, Any], lang: str) -> dict[str, Any]:
    """Readable verdict, alternatives and migration brief for one ``engine.check`` result."""
    result["message"] = VERDICT_TEXT[result["verdict"]][lang]
    if result.get("alternatives"):
        result["alternatives"] = localize_decision(result["alternatives"], lang)
    if result.get("migration"):
        result["migration"]["brief"] = briefs.migration_lines(
            result["migration"], TEXTS, DIMENSION_LABELS, lang
        )
    if result.get("matched_by") in MATCH_TEXT:
        values = {"query": result["query"], **result["model"]}
        result["match_note"] = briefs.fill(MATCH_TEXT[result["matched_by"]][lang], values)
    if result.get("found") and result["verdict"] != "current":
        # The provider's own deprecation page, for what this brief does not cover.
        result["notice"] = lifecycle_sources().get(result["model"]["provider"])
    return result


def lifecycle_sources() -> dict[str, dict[str, str]]:
    """Provider slug -> the official page its deprecation notices were read from."""
    return {
        document["provider"]: {
            "name": document["source"]["name"],
            "url": document["source"]["url"],
        }
        for document in load_lifecycle_files()
    }


def localize_cost(cost: dict[str, Any] | None, lang: str) -> dict[str, Any] | None:
    """Readable notes and price-step warnings for one cost estimate."""
    if not cost:
        return None
    return {
        **cost,
        "notes": [COST_NOTE_TEXT[note][lang] for note in cost["notes"]],
        "warnings": cliff_messages(cost["cliffs"], lang),
    }


def localize_decision(decision: dict[str, Any], lang: str, ranking: int = 5) -> dict[str, Any]:
    """Add readable text to an engine decision and trim claim summaries to one language.

    ``ranking`` caps the ordered candidate list so agent-facing payloads stay small.
    """

    def entry(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if not item:
            return item
        cost = item.get("cost")
        return {
            **item,
            "matched": [
                {
                    "dimension": claim["dimension"],
                    "label": DIMENSIONS[claim["dimension"]].label(lang),
                    "basis": claim["basis"],
                    "summary": claim["summary"][lang],
                    "evidence_url": claim["evidence_url"],
                    "source_name": claim["source_name"],
                }
                for claim in item["matched"]
            ],
            "cost": localize_cost(cost, lang),
            "links": {
                "profile": f"/v1/models/{item['slug']}/profile",
                "html": f"/models/{item['slug']}",
            },
        }

    return {
        **decision,
        "rule": PRIORITY_TEXT[decision["priority"]]["rule"][lang],
        "explanation": explain(decision["reasons"], lang),
        "pick": entry(decision["pick"]),
        "alternatives": {key: entry(value) for key, value in decision["alternatives"].items()},
        "fallbacks": [entry(item) for item in decision["fallbacks"]],
        "ranking": [
            {
                key: item[key]
                for key in ("id", "slug", "name", "provider", "evidence_weight", "index")
            }
            | {"monthly_usd": item["cost"]["monthly_usd"] if item["cost"] else None}
            for item in decision["ranking"][:ranking]
        ],
    }


def localize_route(route: dict[str, Any], lang: str) -> dict[str, Any]:
    """Readable text for ``engine.route`` plus a config block that echoes the caller's ids."""
    text = ROUTE_TEXT

    def step(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if not item:
            return item
        cost = item.get("cost")
        return {
            **item,
            "matched": [
                {
                    "dimension": claim["dimension"],
                    "label": DIMENSIONS[claim["dimension"]].label(lang),
                    "basis": claim["basis"],
                    "summary": claim["summary"][lang],
                    "evidence_url": claim["evidence_url"],
                }
                for claim in item["matched"]
            ],
            "cost": localize_cost(cost, lang),
            "notes": [text["flags"][flag][lang] for flag in item["flags"]],
            # Why it stands at this place: its rank by the rule alone and what moved it.
            "placement": briefs.route_why(item, TEXTS, lang),
        }

    def excluded(item: dict[str, Any]) -> dict[str, Any]:
        return {**item, "message": briefs.route_excluded(item, TEXTS, lang)}

    primary = route["primary"]
    suggestion = route["suggestion"]
    return {
        **route,
        "rule": PRIORITY_TEXT[route["priority"]]["rule"][lang],
        "explanation": explain(route["reasons"], lang),
        "primary": step(primary),
        "fallbacks": [step(item) for item in route["fallbacks"]],
        "excluded": [excluded(item) for item in route["excluded"]],
        "warnings": [
            {**item, "message": briefs.route_warning(item, TEXTS, lang)}
            for item in route["warnings"]
        ],
        "suggestion": {
            key: suggestion[key] for key in ("id", "slug", "name", "provider", "provider_name")
        }
        if suggestion
        else None,
        # The caller's own spelling of each id, ready to paste into a gateway or router.
        "routing": {
            "source": "LLM Hub",
            "primary": primary["query"],
            "fallbacks": [item["query"] for item in route["fallbacks"]],
        }
        if primary
        else None,
    }


def localize_review(review: dict[str, Any], lang: str) -> dict[str, Any]:
    """``engine.review`` with a sentence for every finding, in ``lang``."""
    brief = briefs.review_lines(review, TEXTS, lang)
    items = []
    for item, worded in zip(review["items"], brief["items"], strict=True):
        findings = [
            {**finding, "message": line["text"]}
            for finding, line in zip(item["findings"], worded["lines"], strict=True)
        ]
        items.append({**item, "findings": findings})
    news = [
        {**entry, "message": message}
        for entry, message in zip(review["new_models"], brief["new_models"], strict=True)
    ]
    return {**review, "headline": brief["headline"], "items": items, "new_models": news}


def exported(result: dict[str, Any], lang: str) -> dict[str, Any]:
    """An exporter result with its notes in one language."""
    return {**result, "notes": [note[lang] for note in result["notes"]]}


def export_for_route(route: dict[str, Any], target: str, lang: str) -> dict[str, Any] | None:
    """Gateway configuration for an ``engine.route`` result, or None when nothing is usable."""
    steps = [step for step in [route["primary"], *route["fallbacks"]] if step]
    if not steps:
        return None
    return exported(exporters.export_route(steps, target), lang)


def export_for_team(plan: list[dict[str, Any]], target: str, lang: str) -> dict[str, Any] | None:
    """Gateway configuration for an ``engine.plan_team`` result."""
    routes = {
        item["role"]: [
            {"id": step["id"], "provider": step["provider"], "query": step["id"]}
            for step in [item["decision"]["pick"], *item["decision"]["fallbacks"]]
            if step
        ]
        for item in plan
    }
    if not any(routes.values()):
        return None
    return exported(exporters.export_team(routes, target), lang)


def routing_table(plan: list[dict[str, Any]]) -> dict[str, Any]:
    """A role -> model map with fallbacks, in a shape agent frameworks can load."""
    routes = {}
    for item in plan:
        pick = item["decision"]["pick"]
        if not pick:
            continue
        routes[item["role"]] = {
            "model": pick["id"],
            "provider": pick["provider"],
            "fallbacks": [
                {"model": fallback["id"], "provider": fallback["provider"]}
                for fallback in item["decision"]["fallbacks"]
            ],
        }
    return {"source": "LLM Hub", "routes": routes}


def is_archived(version: ModelVersion) -> bool:
    """Retired, or unverified for a year: still reachable, but left out of default lists."""
    return version.lifecycle_status == "retired" or freshness(version.verified_at)["state"] in {
        "stale",
        "unverified",
    }


def card(version: ModelVersion, lang: str = "en") -> dict[str, Any]:
    """A compact summary used in lists."""
    native = next(
        (item for item in version.offerings if item.channel.channel_type == "native"),
        version.offerings[0] if version.offerings else None,
    )
    return {
        "id": version.id,
        "slug": version.slug,
        "name": version.display_name,
        "provider": {
            "slug": version.provider.slug,
            "name": version.provider.name,
            "logo_url": provider_logo_url(version.provider.slug, version.provider.website_url),
        },
        "family": version.family.name,
        "api_model_id": native.api_model_id if native else None,
        "summary": _text(version.description, version.summary_zh, lang),
        "status": version.lifecycle_status,
        "retirement_at": version.retirement_at,
        "replaced_by": version.replaced_by,
        "archived": is_archived(version),
        "release_date": version.release_date,
        "strengths": strength_briefs(version, lang),
        "limits": {
            "context_window": version.context_window,
            "max_output_tokens": version.max_output_tokens,
        },
        "input_modalities": version.input_modalities,
        "weight_access": version.weight_access,
        "pricing": _price_brief(headline_price(version)),
        "freshness": freshness(version.verified_at),
    }


def _price_brief(price: dict[str, Any] | None) -> dict[str, Any] | None:
    if not price:
        return None
    return {
        key: price[key]
        for key in ("currency", "unit_tokens", "input", "cached_input", "output", "tier_count")
    }


def _recency(version: ModelVersion) -> tuple[float, str]:
    moments = []
    if version.verified_at:
        moments.append(version.verified_at.replace(tzinfo=None))
    if version.release_date:
        moments.append(datetime.combine(version.release_date, datetime.min.time()))
    latest = max(moments) if moments else datetime(1970, 1, 1)
    return (latest.timestamp(), version.display_name)
