"""Read-only verification of the applied cross-catalog batch."""
import json
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parent
report = json.loads((root / "cross-catalog-applied.json").read_text(encoding="utf-8"))
retry = json.loads((root / "cross-catalog-preview.json").read_text(encoding="utf-8"))
assert report["applied"] is True
assert retry["counts"].get("fields_filled", 0) == 0
assert retry["counts"].get("api_ids_added", 0) == 0
assert retry["corroborating_evidence_added"] == 0
with sqlite3.connect("file:llm_hub.db?mode=ro", uri=True) as conn:
    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute(
        "select count(*) from field_evidence e join sources s on s.id=e.source_id "
        "where s.source_type='third_party_catalog' and e.confidence<>'medium'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "select count(*) from model_capabilities c join sources s on s.id=c.source_id "
        "where s.source_type='third_party_catalog' and c.basis<>'editorial'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "select count(*) from sources where source_type='third_party_catalog' and enabled=1"
    ).fetchone()[0] == 0
print("Database integrity, provenance classification, and idempotency: passed")
