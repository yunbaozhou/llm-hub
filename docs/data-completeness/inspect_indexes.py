import json
from pathlib import Path

root = Path(__file__).resolve().parent / "raw/2026-10-22"
for name in ("nvidia", "qwen", "mistral", "deepseek"):
    print("\n" + name)
    data = json.loads((root / f"{name}-hf-index.txt").read_text(encoding="utf-8"))
    for item in data[:100]:
        print(item["id"])
