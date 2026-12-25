"""Gate for data maintenance: run before pushing a catalog update.

Checks, in order:
1. every changed file is one the maintenance runbook allows (ops/data-maintenance.md);
2. the data files load into a brand-new database;
3. the test suite passes.

Exits non-zero with the reason on the first failure.
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = (
    "src/llm_hub/data/flagships/*.json",
    "src/llm_hub/data/lifecycle/*.json",
    "docs/evolution-log.md",
)
# Scratch files the runbook tells the operator to create; never committed.
IGNORED = ("worklist.json", "worklist.md")


def _matches(path: str, rule: str) -> bool:
    """Glob match in which ``*`` never crosses a directory separator."""
    pattern = "[^/]*".join(re.escape(part) for part in rule.split("*"))
    return re.fullmatch(pattern, path) is not None


def disallowed(paths: list[str]) -> list[str]:
    """Changed paths that fall outside the allowed set."""
    return sorted(
        path
        for path in set(paths)
        if path not in IGNORED and not any(_matches(path, rule) for rule in ALLOWED)
    )


def git(*arguments: str) -> list[str]:
    done = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in done.stdout.splitlines() if line.strip()]


def changed_paths(base: str) -> list[str]:
    """Files that differ from the base branch, committed or not, plus untracked files."""
    committed = git("diff", "--name-only", f"{base}...HEAD") if base else []
    working = git("diff", "--name-only", "HEAD")
    untracked = git("ls-files", "--others", "--exclude-standard")
    return committed + working + untracked


def run(label: str, command: list[str], environment: dict[str, str] | None = None) -> None:
    print(f"== {label}: {' '.join(command)}", flush=True)
    done = subprocess.run(command, cwd=ROOT, env={**os.environ, **(environment or {})})
    if done.returncode:
        sys.exit(f"FAILED: {label}")


def main() -> None:
    base = os.environ.get("MAINTENANCE_BASE", "origin/main")
    try:
        paths = changed_paths(base)
    except subprocess.CalledProcessError:
        paths = changed_paths("")
    outside = disallowed(paths)
    if outside:
        sys.exit(
            "FAILED: changes outside the allowed data files:\n  "
            + "\n  ".join(outside)
            + "\nSee ops/data-maintenance.md, step 4."
        )
    print(f"== scope: {len(set(paths))} changed file(s), all within the allowed set")

    with tempfile.TemporaryDirectory() as folder:
        database = f"sqlite:///{Path(folder) / 'gate.db'}"
        run(
            "data loads into a new database",
            ["uv", "run", "llm-hub", "init-db"],
            {"LLM_HUB_DATABASE_URL": database},
        )
    run("tests", ["uv", "run", "pytest", "-q"])
    print("OK: safe to push")


if __name__ == "__main__":
    main()
