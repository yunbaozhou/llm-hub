"""The service's own record of what changed in the catalog.

The static site keeps its history by comparing each build with the one published before.
A running service compares the catalog with the snapshot it took last time: at start-up
(a restart is how new data arrives) and whenever ``llm-hub notify`` runs.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.catalog import history
from llm_hub.config import get_settings
from llm_hub.models import CatalogEvent, CatalogSnapshot


def events(session: Session) -> list[dict[str, Any]]:
    """Every recorded event, newest first."""
    rows = session.scalars(
        select(CatalogEvent).order_by(CatalogEvent.date.desc(), CatalogEvent.id.desc())
    ).all()
    return [row.payload for row in rows]


def record(session: Session, document: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare ``document`` with the last snapshot, store what changed, return the new events.

    The first run has nothing to compare with: it takes the snapshot and, when
    ``history_path`` names a ``changes.json`` (for example the static site's), starts
    from the events recorded there.
    """
    previous = session.get(CatalogSnapshot, 1)
    known = events(session)
    if previous is None:
        found = _imported()
        session.add(CatalogSnapshot(id=1, document=history.snapshot(document)))
    else:
        found = history.diff_catalogs(previous.document, document)
        previous.document = history.snapshot(document)
        previous.recorded_at = datetime.now(UTC)
    merged = history.merge_history(known, found)
    kept = {event["id"] for event in merged}
    before = {event["id"]: event for event in known}
    fresh = [event for event in merged if before.get(event["id"]) != event]
    for event in fresh:
        row = session.get(CatalogEvent, event["id"])
        if row is None:
            session.add(CatalogEvent(id=event["id"], date=event["date"], payload=event))
        else:
            row.date, row.payload = event["date"], event
    for stale in set(before) - kept:
        session.delete(session.get(CatalogEvent, stale))
    session.commit()
    return fresh


def _imported() -> list[dict[str, Any]]:
    path = get_settings().history_path
    try:
        text = Path(path).read_text(encoding="utf-8") if path else ""
    except OSError:
        return []
    return history.parse_document(text)[0]
