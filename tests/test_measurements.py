import io
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

from llm_hub.pipeline import measurements as sync


def archive(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, text in files.items():
            bundle.writestr(name, text)
    return buffer.getvalue()


ECI = """Model version,ECI Score,Release date,Organization,Display name
claude-fable-5-2_max,172.1,2026-11-20,Anthropic,Claude Fable 5.2 (max)
claude-fable-5-2_high,169.0,2026-11-20,Anthropic,Claude Fable 5.2 (high)
gpt-6.3-astra-2026-12-11_xhigh,174.8,2026-12-11,OpenAI,GPT-6.3 Astra (xhigh)
brand-new-model_high,160.0,2026-12-01,Newcomer,Brand New Model (high)
ancient-model,90.0,2023-01-01,Oldco,Ancient Model
no-score,,2026-12-01,OpenAI,No Score
"""
SWE = """Model version,mean_score,stderr,Release date,Organization
claude-fable-5-2_max,0.812,0.01,2026-11-20,Anthropic
"""


def test_split_setting_understands_both_spellings() -> None:
    assert sync.split_setting("gpt-x-2026-01-01_high") == ("gpt-x-2026-01-01", "high")
    assert sync.split_setting("claude-x_32K") == ("claude-x", "32k")
    assert sync.split_setting("Claude X (max)") == ("Claude X", "max")
    assert sync.split_setting("qwen_max_latest") == ("qwen_max_latest", "")


def test_archive_is_matched_to_the_catalog(client: TestClient) -> None:
    models = client.get("/v1/catalog").json()["models"]
    tables = sync.read_archive(
        archive({"data/epoch_capabilities_index.csv": ECI, "swe_bench_verified.csv": SWE})
    )
    document = sync.build_document(tables, models, date(2026, 12, 24))
    found = {(item["model"], item["benchmark"]): item for item in document["results"]}

    fable = found[("anthropic-claude-fable-5-2", "epoch-capabilities-index")]
    assert fable["score"] == 172.1 and fable["setting"] == "max"  # best setting wins
    assert found[("openai-gpt-6-3-astra", "epoch-capabilities-index")]["score"] == 174.8
    # Fractions become percentages.
    assert found[("anthropic-claude-fable-5-2", "swe-bench-verified")]["score"] == 81.2
    # Recent models the catalog lacks are reported as leads; old ones are not.
    assert [lead["model"] for lead in document["leads"]] == ["Brand New Model"]
    assert document["source"]["license"] == "CC BY 4.0"
    assert "Brand New Model (Newcomer)" in sync.report(document)
    assert "epoch_capabilities_index.csv [6]" in sync.describe(tables)


def test_write_skips_when_only_the_date_changed(client: TestClient, tmp_path) -> None:
    models = client.get("/v1/catalog").json()["models"]
    tables = sync.read_archive(archive({"epoch_capabilities_index.csv": ECI}))
    path = tmp_path / "epoch.json"
    assert sync.write_document(sync.build_document(tables, models, date(2026, 12, 24)), path)
    assert not sync.write_document(sync.build_document(tables, models, date(2026, 12, 25)), path)


def test_fetch_refuses_other_hosts() -> None:
    with pytest.raises(ValueError, match="Refusing"):
        sync.fetch_archive("https://example.com/benchmark_data.zip")
    with pytest.raises(ValueError, match="Refusing"):
        sync.fetch_archive("http://epoch.ai/data/benchmark_data.zip")


def test_measurements_become_independent_evidence(client: TestClient) -> None:
    profile = client.get("/v1/models/gpt-6.3-astra/profile").json()
    result = next(
        item for item in profile["benchmarks"] if item["benchmark"] == "epoch-capabilities-index"
    )
    assert result["reported_by"] == "independent"
    assert result["source_name"] == "Epoch AI Benchmarking Hub"
    catalog = client.get("/v1/catalog").json()
    by_slug = {model["slug"]: model for model in catalog["models"]}
    assert by_slug["openai-gpt-6-3-astra"]["index"] == 174.0
    assert by_slug["moonshot-ai-kimi-k3"]["index"] is None
