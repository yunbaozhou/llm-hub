"""Save registered public catalog responses for cross-source review."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx

SOURCES = {
    "models-dev": "https://models.dev/api.json",
    "openrouter": "https://openrouter.ai/api/v1/models",
    "litellm": "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json",
}
ROOT = Path(__file__).resolve().parent / "raw" / "2026-10-22" / "catalogs"


def fetch(item: tuple[str, str]) -> dict:
    key, url = item
    with httpx.Client(proxy="http://127.0.0.1:7897", timeout=60) as client:
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{key}.json").write_bytes(response.content)
    result = {
        "key": key, "url": url, "status": response.status_code,
        "sha256": hashlib.sha256(response.content).hexdigest(),
        "fetched_at": datetime.now(UTC).isoformat(),
    }
    print(key, len(payload), flush=True)
    return result


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        manifest = list(pool.map(fetch, SOURCES.items()))
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
    )
