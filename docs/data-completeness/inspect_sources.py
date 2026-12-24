"""Print compact, source-located passages for manual evidence review."""
import argparse
import json
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("keys", nargs="*")
parser.add_argument("--pattern", default=r"parameter|context|license|multilingual|bilingual|active")
parser.add_argument("--limit", type=int, default=12)
args = parser.parse_args()
root = Path(__file__).resolve().parent / "raw" / "2026-10-22"
for key in args.keys:
    path = root / f"{key}.txt"
    if not path.exists():
        continue
    print("\n" + key)
    lines = path.read_text(encoding="utf-8").splitlines()
    matches = 0
    for position, line in enumerate(lines):
        if re.search(args.pattern, line, re.I):
            print(f"{position+1}: {line[:650]}")
            matches += 1
            if matches >= args.limit:
                break
