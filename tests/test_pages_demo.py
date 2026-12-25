import importlib.util
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from llm_hub.config import get_settings

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_pages_demo.py"
spec = importlib.util.spec_from_file_location("build_pages_demo", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_pages_site_is_self_contained(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(demo, "OUTPUT", tmp_path)
    demo.main()

    home = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "直接给你答案" in home and 'id="desk-form"' in home
    assert 'data-catalog="/llm-hub/api/catalog.json"' in home
    for name in ("cost", "team", "route", "lifecycle"):
        assert (tmp_path / name / "index.html").exists()
    assert (tmp_path / "models" / "openai-gpt-6-2-sol" / "index.html").exists()
    assert (tmp_path / "models" / "openai-gpt-4-1-mini" / "index.html").exists()
    assert (tmp_path / "compare" / "index.html").exists()
    assert "/admin" not in home and "test-admin-key" not in home
    assert not list(tmp_path.rglob("*.db"))
    assert not list(tmp_path.rglob("admin.*"))

    # The scripts every page loads ship with the site, and the sitemap lists both languages.
    for script in ("engine.js", "briefs.js", "exporters.js", "texts.js"):
        assert (tmp_path / "static" / script).is_file() and f"/static/{script}" in home
    sitemap = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    site = "https://yunbaozhou.github.io/llm-hub"
    assert f"<loc>{site}/</loc>" in sitemap and f"<loc>{site}/en/cost/</loc>" in sitemap
    assert f'hreflang="en" href="{site}/en/models/openai-gpt-6-2-sol/"' in sitemap
    assert sitemap.count("<url>") == len(list(tmp_path.rglob("index.html")))
    assert f"Sitemap: {site}/sitemap.xml" in (tmp_path / "robots.txt").read_text(encoding="utf-8")

    catalog = json.loads((tmp_path / "api" / "catalog.json").read_text(encoding="utf-8"))
    assert len(catalog["models"]) > 100 and catalog["roles"] and catalog["texts"]["reasons"]
    by_id = json.loads((tmp_path / "api" / "models" / "gpt-6.2-sol.json").read_text("utf-8"))
    assert by_id["slug"] == "openai-gpt-6-2-sol" and by_id["strengths"]
    assert (tmp_path / "api" / "lifecycle.json").exists()
    assert (tmp_path / "static" / "engine.js").exists()

    base = demo.BASE_PATH
    for page in tmp_path.rglob("*.html"):
        html = page.read_text(encoding="utf-8")
        for target in re.findall(r'(?:src|href)="([^"#]+)', html):
            if target.startswith("https://"):
                continue
            assert target.startswith(base + "/"), (page, target)
            relative = target.removeprefix(base).split("?")[0].strip("/")
            resolved = tmp_path / relative
            assert resolved.is_file() or (resolved / "index.html").is_file(), (page, target)

    settings = get_settings()
    assert settings.base_path == "" and settings.static_site is False
