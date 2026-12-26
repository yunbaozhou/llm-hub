import importlib.util
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from llm_hub.catalog import engine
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

    # Answers worked out ahead of time agree with what the engine says for the same catalog.
    def answer(name: str) -> dict:
        return json.loads((tmp_path / "api" / name).read_text(encoding="utf-8"))

    coding = answer("decide/coding.json")
    for priority in engine.PRIORITIES:
        expected = engine.decide(catalog["models"], ["coding"], catalog["today"], priority)
        found = coding["priorities"][priority]
        assert found["pick"]["id"] == expected["pick"]["id"]
        assert found["rule"]["zh"] and found["explanation"]["en"]
        assert all("{" not in line for line in found["explanation"]["en"])
        assert found["pick"]["evidence"][0]["evidence_url"].startswith("https://")
    listed = answer("decide/index.json")["answers"]
    assert {item["strength"] for item in listed} == {
        "general",
        *[item["id"] for item in catalog["dimensions"]],
    }
    assert all((tmp_path / "api" / item["file"]).is_file() for item in listed)
    leaving = answer("check/gpt-4.1.json")
    assert leaving["verdict"] == "deprecated" and leaving["as_of"] == catalog["today"]
    assert leaving["message"]["zh"] and leaving["use_instead"]["pick"]["id"]
    assert leaving["migration"]["brief"]["en"][0]["code"] == "target_official"
    assert leaving["migration"]["brief"]["zh"][-1]["code"] == "not_covered"
    current = answer("check/gpt-6.2-sol.json")
    assert current["verdict"] == "current" and current["migration"] is None
    assert current["use_instead"] is None and "gpt-6.2-sol" in current["ids"]
    team = answer("team.json")
    assert {item["role"] for item in team["roles"]} == {item["id"] for item in catalog["roles"]}
    assert set(team["routing"]["routes"]) <= {item["id"] for item in catalog["roles"]}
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


def test_the_static_site_becomes_redirects_once_a_service_is_named(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(demo, "OUTPUT", tmp_path)
    monkeypatch.setenv(demo.SERVICE_ENV, "https://hub.example.com/")
    demo.main()

    home = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=https://hub.example.com"' in home
    cost = (tmp_path / "en/cost/index.html").read_text(encoding="utf-8")
    assert 'href="https://hub.example.com/en/cost"' in cost
    model = next((tmp_path / "models").glob("*/index.html")).read_text(encoding="utf-8")
    assert "https://hub.example.com/models/" in model
    # The data files and the scripts that read them are gone.
    assert not (tmp_path / "api").exists() and not (tmp_path / "static").exists()
    assert not list(tmp_path.rglob("*.json"))
    assert "Disallow: /" in (tmp_path / "robots.txt").read_text(encoding="utf-8")
    assert "https://hub.example.com/llms.txt" in (tmp_path / "llms.txt").read_text(encoding="utf-8")

    monkeypatch.setenv(demo.SERVICE_ENV, "http://hub.example.com")
    with pytest.raises(ValueError, match="https"):
        demo.main()
