"""The Node package at the repository root: its manifest, and its own tests (tests/js)
run against the catalog this service publishes."""

import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
MINIMUM_NODE = 20


def test_node_package_matches_the_python_project() -> None:
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert package["name"] == project["name"]
    assert package["version"] == project["version"]
    assert package["license"] == project["license"]
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["packages"][""]["version"] == package["version"]
    assert lock["packages"][""]["dependencies"] == package["dependencies"]
    # Everything the command line needs to run must ship; the engine is the browser's file.
    assert "src/llm_hub/static/engine.js" in package["files"]
    assert (ROOT / package["bin"]["llm-hub"]).is_file()


def test_node_cli_against_the_published_catalog(client: TestClient, tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    version = subprocess.run([node, "--version"], capture_output=True, text=True, check=True).stdout
    if int(version.lstrip("v").split(".")[0]) < MINIMUM_NODE:
        pytest.skip(f"node {MINIMUM_NODE} or newer is needed, found {version.strip()}")
    scope = ROOT / "node_modules" / "@modelcontextprotocol"
    if not (scope / "server").is_dir() or not (scope / "client").is_dir():
        pytest.skip("node_modules is missing: run `npm ci`")

    catalog_file = tmp_path / "catalog.json"
    catalog_file.write_text(json.dumps(client.get("/v1/catalog").json()), encoding="utf-8")
    tests = sorted(str(path) for path in (ROOT / "tests" / "js").glob("*.test.mjs"))
    assert tests
    done = subprocess.run(
        # The spec reporter repeats failures at the end, where the assertion below shows them.
        [node, "--test", "--test-reporter=spec", *tests],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "LLM_HUB_CATALOG": str(catalog_file),
            "LLM_HUB_CACHE_DIR": str(tmp_path / "cache"),
        },
    )
    assert done.returncode == 0, f"{done.stdout[-6000:]}\n{done.stderr[-2000:]}"
