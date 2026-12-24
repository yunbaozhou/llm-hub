"""Verify saved evidence, current database API shapes, and a zero-change replay."""

import importlib.util
import json
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from llm_hub.api.schemas import ModelVersionRead
from llm_hub.catalog.service import serialize_version
from llm_hub.models import ModelVersion

ROOT = Path(__file__).resolve().parent


def main() -> None:
    applied = json.loads((ROOT / "official-round3-applied.json").read_text(encoding="utf-8"))
    replay = json.loads((ROOT / "official-round3-preview.json").read_text(encoding="utf-8"))
    assert applied["applied"] is True and replay["applied"] is False
    for field in ("fields_filled", "api_ids_added", "offering_features_added",
                  "corroborating_evidence_added"):
        assert replay["counts"].get(field, 0) == 0, field
    with sqlite3.connect("file:llm_hub.db?mode=ro", uri=True) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    spec = importlib.util.spec_from_file_location("official_round3", ROOT / "official_round3.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    importer = module.load_script("enrich_catalog")
    facts = json.loads((ROOT / "official-round3-facts.json").read_text(encoding="utf-8"))
    importer.validate_snapshots(ROOT, facts)
    engine = create_engine("sqlite:///file:llm_hub.db?mode=ro&uri=true")
    with Session(engine, autoflush=False) as session:
        versions = session.scalars(select(ModelVersion)).all()
        for model in versions:
            ModelVersionRead.model_validate(serialize_version(model))
        current = importer.audit(session)
        for field in ("models_without_api_id", "models_without_capabilities"):
            assert current[field] == applied["after"][field]
    engine.dispose()
    print(f"Verified {len(facts)} official facts and {len(versions)} live catalog API records; "
          "database integrity and zero-change replay passed.")


if __name__ == "__main__":
    main()
