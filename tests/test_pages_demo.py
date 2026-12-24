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
    assert "每个模型擅长什么" in home
    assert 'id="finder-form"' not in home  # multi-select needs the running service
    assert (tmp_path / "pick" / "coding" / "index.html").exists()
    assert (tmp_path / "models" / "openai-gpt-6-2-sol" / "index.html").exists()
    assert (tmp_path / "models" / "openai-gpt-4-1-mini" / "index.html").exists()
    assert (tmp_path / "compare" / "index.html").exists()
    assert "/admin" not in home and "test-admin-key" not in home
    assert not list(tmp_path.rglob("*.db"))
    assert not list(tmp_path.rglob("admin.*"))

    flagships = json.loads((tmp_path / "data" / "flagships.json").read_text(encoding="utf-8"))
    assert all(item["strengths"] for item in flagships["data"] if item["slug"].endswith("sol"))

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
