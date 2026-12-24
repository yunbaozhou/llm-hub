"""Read-only inventory of unresolved catalog fields and exact external IDs."""
import json
import sqlite3
import sys

conn = sqlite3.connect("llm_hub.db")
conn.row_factory = sqlite3.Row
if len(sys.argv) > 1:
    for row in conn.execute(
        "select m.* from model_versions m join providers p on p.id=m.provider_id "
        "where p.slug=? order by external_id", (sys.argv[1],)
    ):
        print(json.dumps(dict(row), ensure_ascii=False))
else:
    for table in ("channels", "model_families"):
        print(table)
        for row in conn.execute(f"select * from {table}"):
            print(json.dumps(dict(row), ensure_ascii=False))
conn.close()
