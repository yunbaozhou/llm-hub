"""Sync leaderboards from Arena's open dataset.

Arena (formerly LMArena) publishes its leaderboards as the Hugging Face dataset
``lmarena-ai/leaderboard-dataset`` under CC BY 4.0. Its ratings are not task
accuracy: the chat arenas rank models by which answer people preferred in blind
side-by-side votes, and the agent index is estimated from real agent sessions on
Arena's own site. Each benchmark's description says which, and the catalog keeps
them apart from measurements of task correctness.

Rows are read through the dataset viewer's JSON API, so no extra dependency is
needed. A failed download never removes what was synced before.
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from llm_hub.catalog.engine import normalize
from llm_hub.config import PACKAGE_ROOT
from llm_hub.pipeline.measurements import _DATE_SUFFIX, catalog_keys, find_model

API_URL = "https://datasets-server.huggingface.co/rows"
ALLOWED_HOST = "datasets-server.huggingface.co"
DATASET = "lmarena-ai/leaderboard-dataset"
OUTPUT = PACKAGE_ROOT / "data" / "measurements" / "arena.json"
SOURCE = {
    "name": "Arena leaderboard dataset",
    "url": "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "citation": "Arena (lmarena-ai), 'leaderboard-dataset'. Published on Hugging Face.",
}
PAGE = 100
MAX_PAGES = 40
# A board that had at least this many catalog models and now has none has changed shape.
KEEP_FLOOR = 3
# Unmatched names this high on a board are reported as models the catalog should add.
LEAD_RANKS = 25


class ArenaUnavailable(RuntimeError):
    """The dataset could not be read; what was synced before stays in place."""


@dataclass(frozen=True)
class Board:
    benchmark: str
    # Subset of the dataset, as named on Hugging Face.
    config: str
    # Columns that may hold the score, first present wins: subsets differ.
    score_columns: tuple[str, ...]
    category: str = "overall"


BOARDS = (
    Board("arena-agent-index", "agent_capability", ("index_score", "rating", "score")),
    Board("arena-search", "search", ("rating", "index_score")),
    Board("arena-vision", "vision", ("rating", "index_score")),
    Board("arena-webdev", "webdev", ("rating", "index_score")),
)
NAME_COLUMNS = ("model_name", "model")
DATE_COLUMN = "leaderboard_publish_date"


def fetch_rows(
    config: str, split: str = "latest", client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    """Every row of one subset's split, read page by page from the fixed API host."""
    own = client is None
    client = client or httpx.Client(timeout=60, follow_redirects=False)
    rows: list[dict[str, Any]] = []
    try:
        for page in range(MAX_PAGES):
            response = client.get(
                API_URL,
                params={
                    "dataset": DATASET,
                    "config": config,
                    "split": split,
                    "offset": page * PAGE,
                    "length": PAGE,
                },
            )
            if response.url.host != ALLOWED_HOST or response.is_redirect:
                raise ArenaUnavailable(f"{config}: unexpected redirect")
            if response.status_code != 200:
                raise ArenaUnavailable(f"{config}: HTTP {response.status_code}")
            payload = response.json()
            batch = [item.get("row", {}) for item in payload.get("rows", [])]
            rows += batch
            total = payload.get("num_rows_total")
            if not batch or (isinstance(total, int) and len(rows) >= total):
                return rows
        return rows
    except (httpx.HTTPError, ValueError) as error:
        raise ArenaUnavailable(f"{config}: {error}") from error
    finally:
        if own:
            client.close()


def fetch_tables() -> dict[str, list[dict[str, Any]]]:
    with httpx.Client(timeout=60, follow_redirects=False) as client:
        return {board.config: fetch_rows(board.config, client=client) for board in BOARDS}


def _name(row: dict[str, Any]) -> str:
    return next((str(row[key]).strip() for key in NAME_COLUMNS if row.get(key)), "")


def _score(row: dict[str, Any], board: Board) -> float | None:
    for column in board.score_columns:
        value = row.get(column)
        if isinstance(value, int | float) and not isinstance(value, bool):
            return round(float(value), 1)
    return None


def latest_rows(rows: list[dict[str, Any]], board: Board) -> tuple[list[dict[str, Any]], str]:
    """Rows of the board's category from the most recent publication, and its date."""
    wanted = [row for row in rows if (row.get("category") or board.category) == board.category]
    dates = sorted({str(row.get(DATE_COLUMN) or "")[:10] for row in wanted})
    newest = dates[-1] if dates else ""
    return [row for row in wanted if str(row.get(DATE_COLUMN) or "")[:10] == newest], newest


def _match(name: str, keys: dict[str, tuple[str, set[str]]]) -> tuple[str | None, str]:
    """Catalog slug and run setting for an Arena display name such as ``GPT-6 Sol (Max)``.

    Arena sometimes appends a snapshot date the catalog does not carry
    (``DeepSeek-V4.1-Flash-20261017``); the name is tried again without it, and the
    usual rule still applies that a dated result never lands on another snapshot.
    """
    slug, setting, _ = find_model({"Model": name}, keys)
    if slug:
        return slug, setting
    base = name.split("(")[0].strip()
    undated = _DATE_SUFFIX.sub("", base)
    if undated != base:
        snapshot = _DATE_SUFFIX.search(base)
        found = keys.get(normalize(undated))
        if found and snapshot:
            catalog_slug, dates = found
            if "" in dates or snapshot.group(1).replace("-", "") in dates:
                return catalog_slug, setting
    return None, setting


def build_document(
    tables: dict[str, list[dict[str, Any]]], models: list[dict[str, Any]], today: date
) -> dict[str, Any]:
    """Match each board's latest publication to the catalog, best setting per model."""
    keys = catalog_keys(models)
    best: dict[tuple[str, str], dict[str, Any]] = {}
    coverage: dict[str, dict[str, Any]] = {}
    leads: dict[str, dict[str, Any]] = {}
    for board in BOARDS:
        rows, published = latest_rows(tables.get(board.config, []), board)
        scored = [row for row in rows if _score(row, board) is not None and _name(row)]
        top = sorted(scored, key=lambda row: -(_score(row, board) or 0))[:LEAD_RANKS]
        high = {id(row) for row in top}
        matched_rows = 0
        for row in rows:
            score, name = _score(row, board), _name(row)
            if score is None or not name:
                continue
            slug, setting = _match(name, keys)
            if not slug:
                bare = name.split("(")[0].strip()
                if id(row) in high and normalize(bare) not in leads:
                    leads[normalize(bare)] = {
                        "organization": str(row.get("organization") or ""),
                        "model": bare,
                        "released": published or "",
                        "score": score,
                        "source": board.benchmark,
                    }
                continue
            matched_rows += 1
            current = best.get((slug, board.benchmark))
            if current is None or score > current["score"]:
                best[(slug, board.benchmark)] = {
                    "model": slug,
                    "benchmark": board.benchmark,
                    "score": score,
                    "setting": setting,
                    "arena_model": name,
                    "published": published or None,
                }
        coverage[board.benchmark] = {
            "rows": len(rows),
            "matched_rows": matched_rows,
            "published": published or None,
        }
    results = sorted(best.values(), key=lambda item: (item["benchmark"], -item["score"]))
    counts: dict[str, int] = defaultdict(int)
    for item in results:
        counts[item["benchmark"]] += 1
    for name, item in coverage.items():
        item["models"] = counts.get(name, 0)
    return {
        "source": SOURCE,
        "external_sources": {},
        "retrieved_at": today.isoformat(),
        "coverage": coverage,
        "results": results,
        # Strong models on a board that the catalog does not hold yet, for the release watch.
        "leads": sorted(leads.values(), key=lambda item: (item["source"], -item["score"])),
    }


def emptied(document: dict[str, Any], path: Path = OUTPUT) -> list[str]:
    """Boards that had catalog models before and have none now: a sign the data changed shape."""
    if not path.exists():
        return []
    previous = json.loads(path.read_text(encoding="utf-8"))["coverage"]
    return [
        name
        for name, item in previous.items()
        if item.get("models", 0) >= KEEP_FLOOR
        and not document["coverage"].get(name, {}).get("models", 0)
    ]


def describe(tables: dict[str, list[dict[str, Any]]]) -> str:
    """Columns, categories, dates and sample names per subset: used to extend BOARDS."""
    lines = []
    for board in BOARDS:
        rows = tables.get(board.config, [])
        columns = ", ".join(rows[0].keys()) if rows else ""
        categories = sorted({str(row.get("category")) for row in rows})
        latest, published = latest_rows(rows, board)
        lines.append(f"arena/{board.config} [{len(rows)}]: {columns}")
        lines.append(f"  categories: {', '.join(categories[:40])}")
        lines.append(f"  latest '{board.category}' publication: {published}, {len(latest)} rows")
        if latest:
            lines.append(f"  first row: {json.dumps(latest[0], ensure_ascii=False)[:400]}")
            lines.append(f"  names: {'; '.join(_name(row) for row in latest[:25])}")
    return "\n".join(lines)


def report(document: dict[str, Any]) -> str:
    lines = [f"Arena leaderboards, retrieved {document['retrieved_at']}"]
    for name, item in document["coverage"].items():
        lines.append(
            f"- {name}: {item['models']} catalog models ({item['matched_rows']} of "
            f"{item['rows']} rows matched), published {item['published']}"
        )
    return "\n".join(lines)
