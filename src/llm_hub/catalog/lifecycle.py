"""Lifecycle policy: when a model leaves the recommended set, and why.

Two inputs change a model's lifecycle status, and nothing else does:

1. A provider notice recorded under ``llm_hub/data/lifecycle`` (or entered in
   the maintenance console), citing the provider's deprecation page.
2. The calendar: once a recorded deprecation or retirement date has passed,
   the status follows it.

A model that merely disappears from a page is never retired by this module;
records that go unverified are archived by their freshness state instead.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from llm_hub.domain.enums import LifecycleStatus
from llm_hub.models import (
    ChangeEvent,
    FieldEvidence,
    LifecycleEvent,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    OfferingPriceTier,
    Provider,
    Source,
)

DATA_DIRECTORY = Path(__file__).resolve().parents[1] / "data" / "lifecycle"
PARSER_VERSION = "lifecycle-v1"
# Statuses a model can still be called under.
CALLABLE = {LifecycleStatus.ACTIVE, LifecycleStatus.PREVIEW, LifecycleStatus.LEGACY}
# Statuses the recommender may suggest for new work.
RECOMMENDABLE = {LifecycleStatus.ACTIVE, LifecycleStatus.PREVIEW}


class LifecycleDataError(ValueError):
    """Raised when a lifecycle notice file breaks the loader's contract."""


@dataclass(frozen=True)
class Transition:
    model: str
    provider: str
    previous: str
    current: str
    reason: str


def effective_status(
    declared: str, deprecated_at: datetime | None, retirement_at: datetime | None, now: datetime
) -> str:
    """The status a record should carry at ``now``, given its recorded dates."""
    if declared == LifecycleStatus.RETIRED:
        return declared
    if retirement_at and _aware(retirement_at) <= now:
        return LifecycleStatus.RETIRED
    if deprecated_at and _aware(deprecated_at) <= now and declared in CALLABLE:
        return LifecycleStatus.DEPRECATED
    return declared


def load_lifecycle_files(directory: Path = DATA_DIRECTORY) -> list[dict[str, Any]]:
    documents = []
    allowed = {item.value for item in LifecycleStatus}
    for path in sorted(directory.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if not document.get("source", {}).get("url", "").startswith("https://"):
            raise LifecycleDataError(f"{path.name}: an https source is required")
        priced = [notice for notice in document["notices"] if notice.get("price")]
        if priced and not document.get("price_source", {}).get("url", "").startswith("https://"):
            raise LifecycleDataError(f"{path.name}: prices need an https price_source")
        for notice in document["notices"]:
            if notice.get("status") not in allowed:
                raise LifecycleDataError(f"{path.name}:{notice.get('model')}: unknown status")
            price = notice.get("price")
            if price and not all(
                isinstance(price.get(key), int | float) and price[key] > 0
                for key in ("input", "output")
            ):
                raise LifecycleDataError(
                    f"{path.name}:{notice['model']}: a price needs input and output rates"
                )
        documents.append(document)
    return documents


def apply_lifecycle_notices(
    session: Session, directory: Path = DATA_DIRECTORY, now: datetime | None = None
) -> list[Transition]:
    """Record provider deprecation notices against catalog versions."""
    now = now or datetime.now(UTC)
    transitions: list[Transition] = []
    for document in load_lifecycle_files(directory):
        provider = session.scalar(select(Provider).where(Provider.slug == document["provider"]))
        if not provider:
            continue
        verified_at = _moment(document["verified_at"])
        source = _ensure_source(session, provider, document["source"], verified_at)
        # Prices are checked on their own date: a notice can stand while a price is re-read.
        priced_at = _moment(document.get("price_source", {}).get("verified_at")) or verified_at
        price_source = (
            _ensure_source(session, provider, document["price_source"], priced_at, "prices")
            if document.get("price_source")
            else None
        )
        for notice in document["notices"]:
            version = session.scalar(
                select(ModelVersion)
                .where(
                    ModelVersion.provider_id == provider.id,
                    ModelVersion.external_id == notice["model"],
                )
                .options(
                    selectinload(ModelVersion.offerings).selectinload(Offering.price_schedules)
                )
            )
            if not version:
                continue
            if notice.get("price") and price_source:
                _record_price(session, version, price_source, notice["price"], priced_at)
            version.deprecated_at = _moment(notice.get("deprecated_at"))
            version.retirement_at = _moment(notice.get("retirement_at"))
            version.replaced_by = notice.get("replaced_by")
            _record_evidence(session, version, source, notice, verified_at)
            target = effective_status(
                notice["status"], version.deprecated_at, version.retirement_at, now
            )
            change = _transition(
                session, version, target, source.url, "provider notice", verified_at
            )
            if change:
                transitions.append(change)
    session.flush()
    return transitions


def apply_lifecycle_policy(session: Session, now: datetime | None = None) -> list[Transition]:
    """Move every record whose recorded deprecation or retirement date has passed."""
    now = now or datetime.now(UTC)
    transitions: list[Transition] = []
    versions = session.scalars(
        select(ModelVersion)
        .where(ModelVersion.deprecated_at.is_not(None) | ModelVersion.retirement_at.is_not(None))
        .options(selectinload(ModelVersion.offerings), selectinload(ModelVersion.provider))
    ).all()
    for version in versions:
        target = effective_status(
            version.lifecycle_status, version.deprecated_at, version.retirement_at, now
        )
        change = _transition(session, version, target, None, "recorded date passed", now)
        if change:
            transitions.append(change)
    session.flush()
    return transitions


def upcoming_retirements(session: Session, within_days: int, now: datetime | None = None):
    """Versions still callable whose recorded retirement date is near."""
    now = now or datetime.now(UTC)
    rows = []
    versions = session.scalars(
        select(ModelVersion)
        .where(ModelVersion.retirement_at.is_not(None), ModelVersion.is_active.is_(True))
        .options(selectinload(ModelVersion.provider))
    ).all()
    for version in versions:
        days = (_aware(version.retirement_at) - now).days
        if version.lifecycle_status != LifecycleStatus.RETIRED and 0 <= days <= within_days:
            rows.append(
                {
                    "provider": version.provider.slug,
                    "model": version.external_id,
                    "retirement_at": _aware(version.retirement_at).date().isoformat(),
                    "days_left": days,
                    "replaced_by": version.replaced_by,
                }
            )
    return sorted(rows, key=lambda item: item["days_left"])


def _transition(
    session: Session,
    version: ModelVersion,
    target: str,
    source_url: str | None,
    reason: str,
    moment: datetime,
) -> Transition | None:
    previous = version.lifecycle_status
    if previous == target:
        return None
    version.lifecycle_status = target
    for offering in version.offerings:
        offering.status = target
    effective = version.retirement_at if target == LifecycleStatus.RETIRED else None
    effective = effective or version.deprecated_at or moment
    key = hashlib.sha256(f"lifecycle:{version.id}:{previous}:{target}".encode()).hexdigest()
    if not session.scalar(select(ChangeEvent).where(ChangeEvent.idempotency_key == key)):
        session.add(
            ChangeEvent(
                idempotency_key=key,
                entity_type="model_version",
                entity_id=version.id,
                event_type="lifecycle_changed",
                field_name="lifecycle_status",
                previous_value={"status": previous},
                current_value={
                    "status": target,
                    "reason": reason,
                    "replaced_by": version.replaced_by,
                },
                source_url=source_url,
                effective_at=effective,
                discovered_at=moment,
                confidence="high",
            )
        )
        session.add(
            LifecycleEvent(
                model_version_id=version.id,
                previous_status=previous,
                current_status=target,
                effective_at=effective,
                discovered_at=moment,
                source_url=source_url or "",
            )
        )
    provider = version.provider.slug if version.provider else ""
    return Transition(version.external_id, provider, previous, target, reason)


def _record_evidence(
    session: Session,
    version: ModelVersion,
    source: Source,
    notice: dict[str, Any],
    verified_at: datetime,
) -> None:
    session.execute(
        delete(FieldEvidence).where(
            FieldEvidence.model_version_id == version.id,
            FieldEvidence.parser_version == PARSER_VERSION,
        )
    )
    session.flush()
    fields = {
        "lifecycle_status": notice["status"],
        "deprecated_at": notice.get("deprecated_at"),
        "retirement_at": notice.get("retirement_at"),
        "replaced_by": notice.get("replaced_by"),
    }
    taken = {
        row.field_name
        for row in session.scalars(
            select(FieldEvidence).where(
                FieldEvidence.model_version_id == version.id,
                FieldEvidence.source_id == source.id,
            )
        )
    }
    for field_name, value in fields.items():
        if value is None or field_name in taken:
            continue
        session.add(
            FieldEvidence(
                model_version_id=version.id,
                source_id=source.id,
                field_name=field_name,
                raw_value=str(value),
                normalized_value=str(value),
                source_location=source.url,
                parser_version=PARSER_VERSION,
                confidence="high",
                verified_at=verified_at,
            )
        )


def _record_price(
    session: Session,
    version: ModelVersion,
    source: Source,
    price: dict[str, Any],
    verified_at: datetime,
) -> None:
    """The price a provider still publishes for a model that is leaving.

    Curated profiles carry their own prices and are left alone; this only fills a gap,
    so that a migration brief can set the old price beside the replacement's.
    """
    offerings = sorted(version.offerings, key=lambda item: (item.id_type != "fixed", item.id))
    if not offerings:
        return
    offering = offerings[0]
    if any(schedule.source_id != source.id for schedule in offering.price_schedules):
        return
    for schedule in list(offering.price_schedules):
        session.delete(schedule)
    session.flush()
    schedule = OfferingPriceSchedule(
        offering_id=offering.id,
        source_id=source.id,
        currency=price.get("currency", "USD"),
        unit_tokens=1_000_000,
        verified_at=verified_at,
    )
    schedule.tiers.append(
        OfferingPriceTier(
            position=0,
            name="standard",
            conditions={},
            input_rate=Decimal(str(price["input"])),
            cached_input_rate=(
                Decimal(str(price["cached_input"])) if price.get("cached_input") else None
            ),
            output_rate=Decimal(str(price["output"])),
        )
    )
    session.add(schedule)
    session.flush()
    session.expire(offering, ["price_schedules"])


def _ensure_source(
    session: Session,
    provider: Provider,
    item: dict[str, str],
    verified_at: datetime,
    kind: str = "lifecycle",
) -> Source:
    slug = f"{provider.slug}-{kind}" if kind == "lifecycle" else f"{provider.slug}-lifecycle-{kind}"
    source = session.scalar(select(Source).where(Source.slug == slug))
    if not source:
        source = Source(provider_id=provider.id, slug=slug)
        session.add(source)
    source.name = item["name"]
    source.url = item["url"]
    source.source_type = "documentation"
    source.official_domains = [item["url"].split("/")[2]]
    source.adapter = "official_document"
    source.enabled = True
    source.priority = 90
    source.last_success_at = verified_at
    session.flush()
    return source


def _moment(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.combine(date.fromisoformat(value), datetime.min.time(), tzinfo=UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)
