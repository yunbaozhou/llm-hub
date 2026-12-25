"""Daily watch: new releases to add, records due for re-verification, retirements ahead.

The watch never publishes anything. It compares the catalog with a public
model index and reports what a maintainer (or a scheduled agent) should check
against the provider's own documentation. A third-party index is a discovery
lead only; facts still come from official pages.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from llm_hub.catalog.intel import freshness
from llm_hub.catalog.lifecycle import Transition, apply_lifecycle_policy, upcoming_retirements
from llm_hub.catalog.measurements import load_measurement_files
from llm_hub.models import ModelVersion

DISCOVERY_URL = "https://openrouter.ai/api/v1/models"
DISCOVERY_NAME = "OpenRouter model index"
# Index namespace -> catalog provider slug. Only these providers are watched.
WATCHED_PROVIDERS = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "google",
    "x-ai": "xai",
    "deepseek": "deepseek",
    "qwen": "alibaba",
    "alibaba": "alibaba",
    "moonshotai": "moonshot-ai",
    "z-ai": "zhipu-ai",
    "minimax": "minimax",
    "mistralai": "mistral-ai",
    "meta": "meta",
    "meta-llama": "meta",
    "amazon": "amazon",
    "cohere": "cohere",
    "bytedance": "bytedance",
}
# Re-check a current record against its sources at least this often.
REVERIFY_AFTER_DAYS = 45
NEW_RELEASE_WINDOW_DAYS = 60
RETIREMENT_NOTICE_DAYS = 60
_VARIANT = re.compile(r":[a-z0-9-]+$")
_DATE_SUFFIX = re.compile(r"-(20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$")


@dataclass
class WatchReport:
    generated_at: datetime
    new_models: list[dict[str, Any]] = field(default_factory=list)
    reverify: list[dict[str, Any]] = field(default_factory=list)
    retiring: list[dict[str, Any]] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    measured_missing: list[dict[str, Any]] = field(default_factory=list)
    discovery_error: str | None = None

    @property
    def has_findings(self) -> bool:
        return bool(
            self.new_models
            or self.reverify
            or self.retiring
            or self.transitions
            or self.measured_missing
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at.isoformat(),
            "has_findings": self.has_findings,
            "new_models": self.new_models,
            "reverify": self.reverify,
            "retiring": self.retiring,
            "transitions": [item.__dict__ for item in self.transitions],
            "measured_missing": self.measured_missing,
            "discovery_error": self.discovery_error,
        }

    def as_markdown(self) -> str:
        lines = [f"Generated {self.generated_at:%Y-%m-%d %H:%M} UTC.", ""]
        lines += ["## New models to add", ""]
        if self.discovery_error:
            lines += [f"The discovery index could not be read: {self.discovery_error}", ""]
        elif self.new_models:
            lines += [
                f"Seen in the {DISCOVERY_NAME} within {NEW_RELEASE_WINDOW_DAYS} days and missing "
                "here. Verify each against the provider's documentation before adding it to "
                "`src/llm_hub/data/flagships/`.",
                "",
                "| Provider | Index id | Name | First seen |",
                "| --- | --- | --- | --- |",
            ]
            lines += [
                f"| {item['provider']} | `{item['id']}` | {item['name']} | {item['created']} |"
                for item in self.new_models
            ]
            lines.append("")
        else:
            lines += ["None.", ""]
        lines += ["## Measured independently but missing here", ""]
        if self.measured_missing:
            lines += [
                "Models that Epoch AI or Arena already measure and the catalog does not hold, "
                "strongest first within each source. A missing strong model makes every answer "
                "worse, so add these first (official sources only).",
                "",
                "| Organization | Model | Released or published | Score | Measured on |",
                "| --- | --- | --- | --- | --- |",
            ]
            lines += [
                f"| {item['organization']} | {item['model']} | {item['released']} "
                f"| {item['score']} | {item.get('source', 'epoch-capabilities-index')} |"
                for item in self.measured_missing
            ]
            lines.append("")
        else:
            lines += ["None.", ""]
        lines += ["## Records due for re-verification", ""]
        if self.reverify:
            lines += [
                f"Current records last checked more than {REVERIFY_AFTER_DAYS} days ago.",
                "",
                "| Provider | Models | Last verified |",
                "| --- | --- | --- |",
            ]
            lines += [
                f"| {item['provider']} | {', '.join(item['models'])} | {item['verified_at']} |"
                for item in self.reverify
            ]
            lines.append("")
        else:
            lines += ["None.", ""]
        lines += ["## Retirements ahead", ""]
        if self.retiring:
            lines += [
                "| Provider | Model | Retires | Days left | Replacement |",
                "| --- | --- | --- | --- | --- |",
            ]
            lines += [
                f"| {item['provider']} | `{item['model']}` | {item['retirement_at']} | "
                f"{item['days_left']} | {item['replaced_by'] or 'not stated'} |"
                for item in self.retiring
            ]
            lines.append("")
        else:
            lines += ["None.", ""]
        if self.transitions:
            lines += ["## Status changes applied by date", ""]
            lines += [
                f"- `{item.model}` ({item.provider}): {item.previous} -> {item.current}"
                for item in self.transitions
            ]
            lines.append("")
        return "\n".join(lines)


def normalize(identifier: str) -> str:
    """Reduce an id to a comparable key: no namespace, variant tag, date suffix or separators."""
    value = identifier.lower().split("/")[-1]
    value = _VARIANT.sub("", value)
    value = _DATE_SUFFIX.sub("", value)
    return re.sub(r"[^a-z0-9]+", "", value)


def find_new_models(
    feed: list[dict[str, Any]], known: set[str], now: datetime, window_days: int
) -> list[dict[str, Any]]:
    """Recent index entries from watched providers that the catalog does not hold."""
    found: dict[str, dict[str, Any]] = {}
    for item in feed:
        identifier = str(item.get("id", ""))
        namespace = identifier.split("/")[0]
        if identifier.startswith("~") or namespace not in WATCHED_PROVIDERS:
            continue
        created = item.get("created")
        if not isinstance(created, int | float):
            continue
        moment = datetime.fromtimestamp(created, UTC)
        if (now - moment).days > window_days or moment > now:
            continue
        key = normalize(identifier)
        if not key or key in known or key in found:
            continue
        found[key] = {
            "provider": WATCHED_PROVIDERS[namespace],
            "id": identifier,
            "name": str(item.get("name", identifier)),
            "created": moment.date().isoformat(),
        }
    return sorted(found.values(), key=lambda item: (item["created"], item["id"]), reverse=True)


def known_identifiers(session: Session) -> set[str]:
    known = set()
    for version in session.scalars(
        select(ModelVersion).options(selectinload(ModelVersion.offerings))
    ):
        known.add(normalize(version.external_id))
        known.add(normalize(version.display_name))
        known.update(normalize(offering.api_model_id) for offering in version.offerings)
    return known


def reverification_due(session: Session, now: datetime, max_age_days: int) -> list[dict[str, Any]]:
    """Current, non-archived records whose last verification is older than the limit."""
    groups: dict[tuple[str, str], list[str]] = {}
    versions = session.scalars(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True), ModelVersion.lifecycle_status != "retired")
        .options(selectinload(ModelVersion.provider))
    )
    for version in versions:
        state = freshness(version.verified_at, now)
        if state["state"] in {"stale", "unverified"} or state["age_days"] <= max_age_days:
            continue
        key = (version.provider.slug, state["verified_at"].date().isoformat())
        groups.setdefault(key, []).append(version.display_name)
    return [
        {"provider": provider, "verified_at": verified_at, "models": sorted(models)}
        for (provider, verified_at), models in sorted(groups.items())
    ]


def fetch_discovery_feed(timeout: float = 30.0) -> list[dict[str, Any]]:
    response = httpx.get(DISCOVERY_URL, timeout=timeout, follow_redirects=False)
    response.raise_for_status()
    data = response.json().get("data")
    if not isinstance(data, list):
        raise ValueError("unexpected response shape")
    return data


def run_watch(
    session: Session,
    *,
    feed: list[dict[str, Any]] | None = None,
    offline: bool = False,
    now: datetime | None = None,
) -> WatchReport:
    now = now or datetime.now(UTC)
    report = WatchReport(generated_at=now)
    report.transitions = apply_lifecycle_policy(session, now)
    report.retiring = upcoming_retirements(session, RETIREMENT_NOTICE_DAYS, now)
    report.reverify = reverification_due(session, now, REVERIFY_AFTER_DAYS)
    known = known_identifiers(session)
    for document in load_measurement_files():
        report.measured_missing += sorted(
            (lead for lead in document.get("leads", []) if normalize(lead["model"]) not in known),
            key=lambda lead: -lead["score"],
        )
    if feed is None and not offline:
        try:
            feed = fetch_discovery_feed()
        except (httpx.HTTPError, ValueError) as exc:
            report.discovery_error = f"{type(exc).__name__}: {exc}"
    if feed is not None:
        report.new_models = find_new_models(feed, known, now, NEW_RELEASE_WINDOW_DAYS)
    return report


__all__ = ["WatchReport", "find_new_models", "normalize", "run_watch"]
