import importlib.util
import re
from pathlib import Path

import pytest

from llm_hub.seed import ADDITIONAL_MODELS, PROVIDERS, VERIFIED_AT

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_pages_demo.py"
spec = importlib.util.spec_from_file_location("build_pages_demo", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_pages_renders_public_seed_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "OUTPUT", tmp_path)
    demo.main()

    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert html.count("<details ") == len(PROVIDERS) + len(ADDITIONAL_MODELS)
    assert html.count("<option ") == len(PROVIDERS) + 1
    assert VERIFIED_AT.date().isoformat() in html
    assert "gpt-4.1-mini" in html
    assert "https://platform.openai.com/docs/models" in html
    assert "/admin" not in html and "test-admin-key" not in html
    assert not list(tmp_path.rglob("*.db"))
    for source in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert source.startswith("https://") or (tmp_path / source).exists(), source
