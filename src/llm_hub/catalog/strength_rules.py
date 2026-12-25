"""Deterministic strengths derived from verified facts.

Each rule states its threshold in the generated summary, so a reader can check
the claim against the catalog fields it came from. Rule output is stored with
``basis = rule_derived`` (spec rules) or ``basis = benchmark`` (rank rules) and
is fully rebuilt by :func:`refresh_derived_strengths`.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from llm_hub.domain.strengths import BENCHMARKS, StrengthBasis
from llm_hub.models import (
    BenchmarkResult,
    ModelStrength,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    OfferingPriceTier,
)

LONG_CONTEXT_TOKENS = 1_000_000
# Benchmark places are shared among models verified within this many days.
CURRENT_WITHIN_DAYS = 365
LONG_OUTPUT_TOKENS = 100_000
# A model counts as low-cost when its first published tier is at or under these
# rates per 1M tokens. CNY thresholds use a fixed reference rate of 7 CNY per USD.
LOW_COST_RATES: dict[str, tuple[Decimal, Decimal]] = {
    "USD": (Decimal("0.5"), Decimal("2.5")),
    "CNY": (Decimal("3.5"), Decimal("17.5")),
}
# Benchmark rank rules need a field to rank against and only credit the top places.
BENCHMARK_MIN_FIELD = 3
BENCHMARK_TOP_PLACES = 3
RULE_SOURCE = "LLM Hub rule"


@dataclass(frozen=True)
class DerivedStrength:
    dimension: str
    basis: str
    en: str
    zh: str
    evidence_url: str
    source_name: str = RULE_SOURCE


def _number(value: int) -> str:
    return f"{value:,}"


def _first_price_tier(
    version: ModelVersion,
) -> tuple[OfferingPriceSchedule, OfferingPriceTier] | None:
    schedules = [
        schedule for offering in version.offerings for schedule in offering.price_schedules
    ]
    if not schedules:
        return None
    schedule = max(schedules, key=lambda item: item.verified_at)
    return (schedule, schedule.tiers[0]) if schedule.tiers else None


def spec_strengths(version: ModelVersion, evidence_url: str) -> list[DerivedStrength]:
    """Strengths that follow from one model's own published specs."""
    rule = StrengthBasis.RULE_DERIVED
    found: list[DerivedStrength] = []
    inputs = set(version.input_modalities or [])

    if version.context_window and version.context_window >= LONG_CONTEXT_TOKENS:
        found.append(
            DerivedStrength(
                "long_context",
                rule,
                f"Context window of {_number(version.context_window)} tokens "
                f"(rule: at least {_number(LONG_CONTEXT_TOKENS)}).",
                f"上下文窗口 {_number(version.context_window)} tokens"
                f"（规则：不少于 {_number(LONG_CONTEXT_TOKENS)}）。",
                evidence_url,
            )
        )
    if version.max_output_tokens and version.max_output_tokens >= LONG_OUTPUT_TOKENS:
        found.append(
            DerivedStrength(
                "long_output",
                rule,
                f"Up to {_number(version.max_output_tokens)} output tokens per call "
                f"(rule: at least {_number(LONG_OUTPUT_TOKENS)}).",
                f"单次最多输出 {_number(version.max_output_tokens)} tokens"
                f"（规则：不少于 {_number(LONG_OUTPUT_TOKENS)}）。",
                evidence_url,
            )
        )
    if "image" in inputs:
        found.append(
            DerivedStrength(
                "vision",
                rule,
                "Accepts image input (rule: image listed among input modalities).",
                "支持图片输入（规则：输入模态包含图片）。",
                evidence_url,
            )
        )
    extra = sorted(inputs & {"audio", "video"})
    if extra:
        labels_zh = {"audio": "音频", "video": "视频"}
        names_en = " and ".join(extra)
        names_zh = "、".join(labels_zh[item] for item in extra)
        found.append(
            DerivedStrength(
                "multimodal",
                rule,
                f"Accepts {names_en} input (rule: audio or video among input modalities).",
                f"支持{names_zh}输入（规则：输入模态包含音频或视频）。",
                evidence_url,
            )
        )
    if version.weight_access == "open":
        license_en = f" under {version.license_name}" if version.license_name else ""
        license_zh = f"，许可为 {version.license_name}" if version.license_name else ""
        found.append(
            DerivedStrength(
                "self_hosting",
                rule,
                f"Weights are published{license_en} (rule: weight access is open).",
                f"权重已公开{license_zh}（规则：权重开放）。",
                evidence_url,
            )
        )
    priced = _first_price_tier(version)
    if priced:
        schedule, tier = priced
        limits = LOW_COST_RATES.get(schedule.currency)
        if (
            limits
            and tier.input_rate is not None
            and tier.output_rate is not None
            and tier.input_rate <= limits[0]
            and tier.output_rate <= limits[1]
        ):
            found.append(
                DerivedStrength(
                    "cost_efficiency",
                    rule,
                    f"{schedule.currency} {tier.input_rate.normalize():f} in / "
                    f"{tier.output_rate.normalize():f} out per 1M tokens on its first tier "
                    f"(rule: at most {limits[0].normalize():f} / {limits[1].normalize():f}).",
                    f"首档价格每百万 tokens 输入 {tier.input_rate.normalize():f}、"
                    f"输出 {tier.output_rate.normalize():f} {schedule.currency}"
                    f"（规则：不高于 {limits[0].normalize():f} / {limits[1].normalize():f}）。",
                    schedule.source.url,
                )
            )
    return found


# Said after a claim whose number is not task accuracy, so nobody reads it as one.
METHOD_NOTE = {
    "task": {"en": "", "zh": ""},
    "preference": {
        "en": " This is a rating from blind preference votes, not task accuracy.",
        "zh": "这是盲测偏好投票的评分，不是任务正确率。",
    },
    "usage": {
        "en": " This is estimated from real usage sessions, not a fixed test set.",
        "zh": "这是根据真实使用会话估算的，不是固定题库的成绩。",
    },
}


def benchmark_strengths(
    results: list[BenchmarkResult], current: set[str] | None = None
) -> dict[str, DerivedStrength]:
    """Credit the top third on each benchmark (at least three places).

    Models are ranked by their best setting. When ``current`` is given, only those
    model versions are ranked, so retired models do not take places from models
    someone could actually choose.
    """
    by_benchmark: dict[str, dict[str, BenchmarkResult]] = defaultdict(dict)
    for result in results:
        benchmark = BENCHMARKS.get(result.benchmark_id)
        if not benchmark or (current is not None and result.model_version_id not in current):
            continue
        best = by_benchmark[result.benchmark_id].get(result.model_version_id)
        better = best is None or (
            result.score > best.score if benchmark.higher_is_better else result.score < best.score
        )
        if better:
            by_benchmark[result.benchmark_id][result.model_version_id] = result

    found: dict[str, DerivedStrength] = {}
    # One claim per model and dimension. Task measurements are read last, so when a model
    # places on both, the claim cites the measurement of correctness, not the preference vote.
    ordered = sorted(by_benchmark.items(), key=lambda item: BENCHMARKS[item[0]].method == "task")
    for benchmark_id, best_by_model in ordered:
        if len(best_by_model) < BENCHMARK_MIN_FIELD:
            continue
        benchmark = BENCHMARKS[benchmark_id]
        ranked = sorted(
            best_by_model.values(),
            key=lambda item: item.score,
            reverse=benchmark.higher_is_better,
        )
        places = max(BENCHMARK_TOP_PLACES, -(-len(ranked) // 3))
        for place, result in enumerate(ranked[:places], start=1):
            score = f"{result.score.normalize():f}"
            setting_en = f" ({result.setting} setting)" if result.setting else ""
            setting_zh = f"（{result.setting} 档）" if result.setting else ""
            found[f"{result.model_version_id}:{benchmark.dimension}"] = DerivedStrength(
                benchmark.dimension,
                StrengthBasis.BENCHMARK,
                f"Scores {score} on {benchmark.name}{setting_en}: "
                f"#{place} of the {len(ranked)} current models measured."
                f"{METHOD_NOTE[benchmark.method]['en']}",
                f"{benchmark.name} 得分 {score}{setting_zh}，"
                f"在 {len(ranked)} 个有实测的在售模型中排第 {place}。"
                f"{METHOD_NOTE[benchmark.method]['zh']}",
                result.evidence_url,
                result.source_name,
            )
    return found


def _is_current(version: ModelVersion, now: datetime) -> bool:
    if version.lifecycle_status not in ("active", "preview") or version.verified_at is None:
        return False
    verified = version.verified_at
    if verified.tzinfo is None:
        verified = verified.replace(tzinfo=UTC)
    return (now - verified).days <= CURRENT_WITHIN_DAYS


def refresh_derived_strengths(session: Session) -> int:
    """Rebuild every rule-derived and benchmark-ranked strength. Returns rows written."""
    session.flush()
    versions = list(
        session.scalars(
            select(ModelVersion).options(
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.tiers),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.source),
                selectinload(ModelVersion.evidence),
            )
        ).all()
    )
    results = list(session.scalars(select(BenchmarkResult)).all())
    session.execute(
        delete(ModelStrength).where(
            ModelStrength.basis.in_([StrengthBasis.RULE_DERIVED, StrengthBasis.BENCHMARK])
        )
    )
    now = datetime.now(UTC)
    written = 0
    current = {version.id for version in versions if _is_current(version, now)}
    ranked = benchmark_strengths(results, current)
    for version in versions:
        evidence_url = next(
            (item.source_location for item in version.evidence if item.source_location), ""
        )
        derived = spec_strengths(version, evidence_url)
        derived += [
            strength for key, strength in ranked.items() if key.startswith(f"{version.id}:")
        ]
        for item in derived:
            session.add(
                ModelStrength(
                    model_version_id=version.id,
                    dimension_id=item.dimension,
                    basis=item.basis,
                    summary_en=item.en,
                    summary_zh=item.zh,
                    evidence_url=item.evidence_url,
                    source_name=item.source_name,
                    verified_at=version.verified_at or now,
                )
            )
            written += 1
    session.flush()
    return written
