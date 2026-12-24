"""Inspect exact catalog identities before reviewing cross-source mappings."""
import json
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parent / "raw/2026-10-22/catalogs"
dev = json.loads((root / "models-dev.json").read_text(encoding="utf-8"))
router = json.loads((root / "openrouter.json").read_text(encoding="utf-8"))
lite = json.loads((root / "litellm.json").read_text(encoding="utf-8"))
print("Providers:", ", ".join(dev))
for name in ("mistral", "deepseek", "moonshotai", "alibaba", "zhipuai", "cohere"):
    provider = dev.get(name, {})
    models = provider.get("models", {})
    print(name, list(models)[:12])
    if models:
        key = next(iter(models))
        print(json.dumps(models[key], ensure_ascii=False)[:2200])
print("OPENROUTER", json.dumps(router["data"][0], ensure_ascii=False)[:2400])
for key in ("mistral/mistral-small-2501", "deepseek/deepseek-chat", "command-r-08-2024"):
    print("LITELLM", key, json.dumps(lite.get(key), ensure_ascii=False)[:2400])
with sqlite3.connect("llm_hub.db") as conn:
    for provider, external, name in conn.execute(
        "select p.slug,m.external_id,m.display_name from model_versions m "
        "join providers p on p.id=m.provider_id where not exists "
        "(select 1 from offerings o where o.model_version_id=m.id) order by p.slug"
    ):
        print(provider, external, name)
