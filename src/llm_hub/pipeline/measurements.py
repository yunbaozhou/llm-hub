"""Sync independent measurements from Epoch AI's Benchmarking Hub.

Epoch AI publishes its benchmark runs and the Epoch Capabilities Index as one
ZIP of CSV files under CC BY 4.0, refreshed daily. This module reads that
archive, matches rows to catalog models, and writes a small JSON document that
the catalog loads as ``independent`` benchmark results.

Only files produced by Epoch AI's own runs are read. The archive also carries
results Epoch collected from other projects under their own licences. Those are
read only where the licence clearly allows redistribution (``EXTERNAL_SOURCES``).
"""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from llm_hub.catalog.engine import normalize
from llm_hub.config import PACKAGE_ROOT
from llm_hub.domain.strengths import GENERAL_INDEX

ARCHIVE_URL = "https://epoch.ai/data/benchmark_data.zip"
ALLOWED_HOST = "epoch.ai"
OUTPUT = PACKAGE_ROOT / "data" / "measurements" / "epoch.json"
SOURCE = {
    "name": "Epoch AI Benchmarking Hub",
    "url": "https://epoch.ai/benchmarks",
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "citation": "Epoch AI, 'Capabilities & benchmarking'. Published online at epoch.ai.",
}
# Organizations whose unmatched recent models are worth reporting as release leads.
LEAD_WINDOW_DAYS = 120


@dataclass(frozen=True)
class Measure:
    benchmark: str
    file: str
    score_columns: tuple[str, ...]
    percent: bool
    # Column naming the run setting when it is not part of the model version.
    setting_column: str | None = None
    # Key into EXTERNAL_SOURCES when Epoch collected the data from another project.
    external: str | None = None


# Data Epoch collected from other projects keeps its own licence. Only sources whose
# licence clearly allows redistribution are listed; each is credited in the catalog.
EXTERNAL_SOURCES: dict[str, dict[str, str]] = {
    "metr": {
        "name": "METR time-horizon measurements",
        "url": "https://metr.org/time-horizons/",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "via": "Epoch AI Benchmarking Hub",
    },
}


MEASURES = (
    Measure("epoch-capabilities-index", "eci_scores.csv", ("eci", "ECI Score"), False),
    Measure("mirrorcode", "mirrorcode.csv", ("mean_score", "Best score (across scorers)"), True),
    Measure(
        "frontiermath",
        "frontiermath_tiers_1_3_v2.csv",
        ("mean_score", "Best score (across scorers)"),
        True,
    ),
    Measure(
        "simpleqa-verified",
        "simpleqa_verified.csv",
        ("mean_score", "Best score (across scorers)"),
        True,
    ),
    Measure(
        "furniture-assembly",
        "furniture_assembly.csv",
        ("mean_score", "Best score (across scorers)"),
        True,
    ),
    Measure(
        "metr-time-horizon",
        "metr_time_horizons_external.csv",
        ("Time horizon",),
        False,
        setting_column="METR version",
        external="metr",
    ),
)
# Columns that may name the model, most specific first. ``model_versions`` holds several.
MODEL_COLUMNS = ("Model version", "model_versions", "Model", "Display name", "Model name")
DATE_COLUMNS = ("Release date", "date", "Publication date")
_DATE_SUFFIX = re.compile(r"-(20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$")
# The same suffix written the way leaderboards print names: "Model 1017", "Model-20261017".
_TRAILING_DATE = re.compile(r"[\s-](20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$")
_LIST_SEPARATOR = re.compile(r"[,;|]")
_SETTING = re.compile(
    r"^(\d+k|\d+|none|off|minimal|low|medium|high|xhigh|max|default|"
    r"thinking|nothinking|no-thinking|adaptive|dynamic|standard|pro)$",
    re.IGNORECASE,
)
_PARENTHETICAL = re.compile(r"\s*\(([^)]*)\)\s*$")


def read_archive(data: bytes) -> dict[str, list[dict[str, str]]]:
    """Every CSV in the archive as a list of rows, keyed by bare file name."""
    tables: dict[str, list[dict[str, str]]] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.lower().endswith(".csv"):
                continue
            text = archive.read(name).decode("utf-8-sig", errors="replace")
            tables[Path(name).name] = list(csv.DictReader(io.StringIO(text)))
    return tables


def split_setting(version: str) -> tuple[str, str]:
    """Separate a model version from its run setting: ``gpt-x_high`` -> (``gpt-x``, ``high``)."""
    version = version.strip()
    matched = _PARENTHETICAL.search(version)
    if matched:
        return version[: matched.start()].strip(), matched.group(1).strip().lower()
    base, separator, tail = version.rpartition("_")
    if separator and _SETTING.match(tail):
        return base, tail.lower()
    return version, ""


def date_suffix(identifier: str) -> str:
    """The snapshot date at the end of a model id, digits only, or an empty string."""
    matched = _DATE_SUFFIX.search(identifier.strip().lower().split("/")[-1])
    return matched.group(1).replace("-", "") if matched else ""


def catalog_keys(models: list[dict[str, Any]]) -> dict[str, tuple[str, set[str]]]:
    """Comparable key -> (catalog slug, snapshot dates seen), preferring current records."""
    keys: dict[str, tuple[str, set[str]]] = {}
    ordered = sorted(models, key=lambda model: (model["archived"], model["slug"]))
    for model in ordered:
        names = [model["slug"], model["name"], *[item["id"] for item in model["call"]]]
        if model.get("status") == "preview":
            # Leaderboards often list a model in preview as "<name> Preview".
            names += [f"{model['name']} Preview", *[f"{item['id']}-preview" for item in model["call"]]]
        for name in names:
            key = normalize(name)
            if not key:
                continue
            slug, dates = keys.setdefault(key, (model["slug"], set()))
            if slug == model["slug"]:
                dates.add(date_suffix(name))
    return keys


def find_model(
    row: dict[str, str], keys: dict[str, tuple[str, set[str]]]
) -> tuple[str | None, str, str]:
    """The catalog slug a row refers to, the run setting, and the name Epoch uses.

    A dated snapshot only matches a catalog record that carries the same date or no
    date at all, so results for one snapshot are never credited to another.
    """
    names: list[str] = []
    for column in MODEL_COLUMNS:
        value = (row.get(column) or "").strip()
        if value:
            parts = _LIST_SEPARATOR.split(value) if column == "model_versions" else [value]
            names += [part.strip() for part in parts if part.strip()]
    setting = next((split_setting(name)[1] for name in names if split_setting(name)[1]), "")
    for name in names:
        base, own_setting = split_setting(name)
        found = keys.get(normalize(base))
        if not found:
            continue
        slug, dates = found
        snapshot = date_suffix(base)
        if snapshot and "" not in dates and snapshot not in dates:
            continue
        return slug, own_setting or setting, name
    # Second pass: a snapshot date the catalog does not carry ("Model 1017"). It may only
    # land on a record that has an undated name or id, or that carries the same date.
    for name in names:
        base, own_setting = split_setting(name)
        dated = _TRAILING_DATE.search(base)
        found = keys.get(normalize(base[: dated.start()])) if dated else None
        if found and dated:
            slug, dates = found
            if "" in dates or dated.group(1).replace("-", "") in dates:
                return slug, own_setting or setting, name
    return None, setting, names[0] if names else ""


def _first(row: dict[str, str], columns: tuple[str, ...]) -> str:
    for column in columns:
        value = (row.get(column) or "").strip()
        if value:
            return value
    return ""


def _score(row: dict[str, str], measure: Measure) -> float | None:
    raw = _first(row, measure.score_columns)
    try:
        value = float(raw)
    except ValueError:
        return None
    if measure.percent and value <= 1.0:
        value *= 100
    return round(value, 1)


def build_document(
    tables: dict[str, list[dict[str, str]]], models: list[dict[str, Any]], today: date
) -> dict[str, Any]:
    """Match the archive to the catalog. Keeps each model's best setting per benchmark."""
    keys = catalog_keys(models)
    best: dict[tuple[str, str], dict[str, Any]] = {}
    coverage: dict[str, dict[str, int]] = {}
    unmatched: dict[str, dict[str, Any]] = {}
    for measure in MEASURES:
        rows = tables.get(measure.file, [])
        matched_rows = 0
        for row in rows:
            score = _score(row, measure)
            if score is None:
                continue
            slug, setting, epoch_name = find_model(row, keys)
            released = _first(row, DATE_COLUMNS)[:10]
            if not slug:
                if measure.benchmark == GENERAL_INDEX and epoch_name:
                    display = (row.get("Display name") or "").strip() or epoch_name
                    lead = unmatched.setdefault(
                        normalize(split_setting(display)[0]),
                        {
                            "model": split_setting(display)[0],
                            "organization": (row.get("Organization") or "").strip(),
                            "released": released,
                            "score": score,
                        },
                    )
                    lead["score"] = max(lead["score"], score)
                continue
            matched_rows += 1
            current = best.get((slug, measure.benchmark))
            if current is None or score > current["score"]:
                best[(slug, measure.benchmark)] = {
                    "model": slug,
                    "benchmark": measure.benchmark,
                    "score": score,
                    "setting": (row.get(measure.setting_column) or "").strip()
                    if measure.setting_column
                    else setting,
                    **({"source": measure.external} if measure.external else {}),
                    "epoch_model": epoch_name,
                    "released": released or None,
                }
        coverage[measure.benchmark] = {"rows": len(rows), "matched_rows": matched_rows}
    results = sorted(best.values(), key=lambda item: (item["benchmark"], -item["score"]))
    per_benchmark: dict[str, int] = defaultdict(int)
    for item in results:
        per_benchmark[item["benchmark"]] += 1
    for name, count in per_benchmark.items():
        coverage[name]["models"] = count
    recent = [
        lead
        for lead in unmatched.values()
        if lead["released"] and _days_ago(lead["released"], today) <= LEAD_WINDOW_DAYS
    ]
    used = dict.fromkeys(item["source"] for item in results if item.get("source"))
    return {
        "source": SOURCE,
        "external_sources": {key: EXTERNAL_SOURCES[key] for key in used},
        "retrieved_at": today.isoformat(),
        "coverage": coverage,
        "results": results,
        "leads": sorted(recent, key=lambda lead: lead["released"], reverse=True)[:40],
    }


def _days_ago(value: str, today: date) -> int:
    try:
        return (today - date.fromisoformat(value)).days
    except ValueError:
        return 10**6


def fetch_archive(url: str = ARCHIVE_URL) -> bytes:
    """Download the archive, following redirects only within epoch.ai."""
    for _ in range(4):
        host = httpx.URL(url).host
        if httpx.URL(url).scheme != "https" or not (
            host == ALLOWED_HOST or host.endswith(f".{ALLOWED_HOST}")
        ):
            raise ValueError(f"Refusing to fetch measurements from {host}")
        response = httpx.get(url, timeout=60, follow_redirects=False)
        if response.is_redirect:
            url = str(response.next_request.url) if response.next_request else ""
            continue
        response.raise_for_status()
        return response.content
    raise ValueError("Too many redirects while fetching measurements")


def describe(tables: dict[str, list[dict[str, str]]]) -> str:
    """File names, row counts and column headers: used to extend MEASURES."""
    lines = []
    for name in sorted(tables):
        rows = tables[name]
        header = ", ".join(rows[0].keys()) if rows else ""
        lines.append(f"{name} [{len(rows)}]: {header}")
        if rows and any(name == measure.file for measure in MEASURES):
            lines.append(f"  first row: {json.dumps(rows[0], ensure_ascii=False)[:600]}")
    return "\n".join(lines)


def report(document: dict[str, Any]) -> str:
    lines = [f"Epoch AI measurements, retrieved {document['retrieved_at']}"]
    for name, item in document["coverage"].items():
        lines.append(
            f"- {name}: {item.get('models', 0)} catalog models "
            f"({item['matched_rows']} of {item['rows']} rows matched)"
        )
    if document["leads"]:
        lines.append("")
        lines.append("Recent models measured by Epoch AI that the catalog does not have:")
        for lead in document["leads"]:
            lines.append(
                f"- {lead['model']} ({lead['organization'] or 'unknown'}), "
                f"released {lead['released']}, ECI {lead['score']}"
            )
    return "\n".join(lines)


def write_document(document: dict[str, Any], path: Path = OUTPUT) -> bool:
    """Write the document. Returns False when only the retrieval date would change."""
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if all(previous.get(key) == document[key] for key in ("results", "leads", "coverage")):
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True
