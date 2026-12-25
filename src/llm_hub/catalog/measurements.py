"""Load synced independent measurements into the catalog as benchmark results."""

import json
from datetime import date
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from llm_hub.config import PACKAGE_ROOT
from llm_hub.domain.strengths import BENCHMARKS
from llm_hub.models import BenchmarkResult, ModelVersion

MEASUREMENTS_DIR = PACKAGE_ROOT / "data" / "measurements"


def load_measurement_files() -> list[dict[str, Any]]:
    if not MEASUREMENTS_DIR.exists():
        return []
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(MEASUREMENTS_DIR.glob("*.json"))
    ]


def apply_measurements(session: Session, documents: list[dict[str, Any]] | None = None) -> int:
    """Replace each source's results with the ones in its document. Returns rows written."""
    written = 0
    for document in load_measurement_files() if documents is None else documents:
        source = document["source"]
        external = document.get("external_sources", {})
        benchmarks = {item["benchmark"] for item in document["results"]} & set(BENCHMARKS)
        names = [source["name"], *[item["name"] for item in external.values()]]
        session.execute(delete(BenchmarkResult).where(BenchmarkResult.source_name.in_(names)))
        versions = {
            version.slug: version
            for version in session.scalars(
                select(ModelVersion).where(
                    ModelVersion.slug.in_({item["model"] for item in document["results"]})
                )
            )
        }
        retrieved = date.fromisoformat(document["retrieved_at"])
        for item in document["results"]:
            version = versions.get(item["model"])
            if version is None or item["benchmark"] not in benchmarks:
                continue
            session.add(
                BenchmarkResult(
                    model_version_id=version.id,
                    benchmark_id=item["benchmark"],
                    score=item["score"],
                    setting=item.get("setting") or "",
                    reported_by="independent",
                    evidence_url=BENCHMARKS[item["benchmark"]].url,
                    source_name=external[item["source"]]["name"]
                    if item.get("source") in external
                    else source["name"],
                    published_at=retrieved,
                )
            )
            written += 1
    session.flush()
    return written
