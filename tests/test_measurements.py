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


ECI = """Model,Display name,eci,date,Organization,model_versions
claude-fable-5-2,Claude Fable 5.2,172.1,2026-11-20,Anthropic,"claude-fable-5-2_max, claude-fable-5-2_high"
gpt-6.3-astra,GPT-6.3 Astra,174.8,2026-12-11,OpenAI,gpt-6.3-astra-2026-12-11_xhigh
gpt-4o-2024-11-20,GPT-4o (Nov 2024),120.0,2024-11-20,OpenAI,gpt-4o-2024-11-20
brand-new-model,Brand New Model,160.0,2026-12-01,Newcomer,brand-new-model_high
ancient-model,Ancient Model,90.0,2023-01-01,Oldco,ancient-model
no-score,No Score,,2026-12-01,OpenAI,no-score
"""
CODE = """Model version,mean_score,stderr,Release date,Organization
claude-fable-5-2_max,0.812,0.01,2026-11-20,Anthropic
claude-fable-5-2_high,0.700,0.01,2026-11-20,Anthropic
"""


HORIZONS = """Model version,Time horizon,METR version,Release date,Organization
claude-fable-5-2,310.5,1.0,2026-11-20,Anthropic
claude-fable-5-2,402.25,1.1,2026-11-20,Anthropic
gpt-6.3-astra-2026-12-11,95,1.1,2026-12-11,OpenAI
"""


def test_external_results_keep_their_own_source_and_setting(client: TestClient) -> None:
    models = client.get("/v1/catalog").json()["models"]
    tables = sync.read_archive(
        archive({"metr_time_horizons_external.csv": HORIZONS, "eci_scores.csv": ECI})
    )
    document = sync.build_document(tables, models, date(2026, 12, 24))
    found = {(item["model"], item["benchmark"]): item for item in document["results"]}
    best = found[("anthropic-claude-fable-5-2", "metr-time-horizon")]
    # The best run wins and its suite version is the setting; the value is not a percentage.
    assert best["score"] == 402.2 and best["setting"] == "1.1"
    assert best["source"] == "metr"
    assert found[("openai-gpt-6-3-astra", "metr-time-horizon")]["score"] == 95.0
    # The external project is credited with its own licence; Epoch's own rows are not tagged.
    assert document["external_sources"]["metr"]["license"] == "CC BY 4.0"
    assert "source" not in found[("anthropic-claude-fable-5-2", "epoch-capabilities-index")]


def test_split_setting_understands_both_spellings() -> None:
    assert sync.split_setting("gpt-x-2026-01-01_high") == ("gpt-x-2026-01-01", "high")
    assert sync.split_setting("claude-x_32K") == ("claude-x", "32k")
    assert sync.split_setting("Claude X (max)") == ("Claude X", "max")
    assert sync.split_setting("qwen_max_latest") == ("qwen_max_latest", "")


def test_archive_is_matched_to_the_catalog(client: TestClient) -> None:
    models = client.get("/v1/catalog").json()["models"]
    tables = sync.read_archive(archive({"data/eci_scores.csv": ECI, "mirrorcode.csv": CODE}))
    document = sync.build_document(tables, models, date(2026, 12, 24))
    found = {(item["model"], item["benchmark"]): item for item in document["results"]}

    fable = found[("anthropic-claude-fable-5-2", "epoch-capabilities-index")]
    assert fable["score"] == 172.1 and fable["setting"] == "max"  # best setting wins
    assert found[("openai-gpt-6-3-astra", "epoch-capabilities-index")]["score"] == 174.8
    # Fractions become percentages.
    code = found[("anthropic-claude-fable-5-2", "mirrorcode")]
    assert code["score"] == 81.2 and code["setting"] == "max"
    # A result for one dated snapshot is not credited to a different snapshot.
    assert not any(item["epoch_model"].startswith("gpt-4o-2024-11-20") for item in found.values())
    # Recent models the catalog lacks are reported as leads; old ones are not.
    assert [lead["model"] for lead in document["leads"]] == ["Brand New Model"]
    assert document["source"]["license"] == "CC BY 4.0"
    assert "Brand New Model (Newcomer)" in sync.report(document)
    assert "eci_scores.csv [6]" in sync.describe(tables)


def test_write_skips_when_only_the_date_changed(client: TestClient, tmp_path) -> None:
    models = client.get("/v1/catalog").json()["models"]
    tables = sync.read_archive(archive({"eci_scores.csv": ECI}))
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


def test_names_as_leaderboards_print_them_still_find_the_model() -> None:
    from llm_hub.pipeline.measurements import catalog_keys, find_model

    def record(slug: str, name: str, ids: list[str], status: str = "active") -> dict:
        calls = [{"id": item} for item in ids]
        return {"slug": slug, "name": name, "call": calls, "archived": False, "status": status}

    keys = catalog_keys(
        [
            record("lab-quick", "Quick 5", ["quick-5"], status="preview"),
            record("lab-steady", "Steady 4", ["steady-4"]),
            record("lab-dated", "Dated 3", ["dated-3-20260101"]),
        ]
    )
    # A model in preview is listed as "<name> Preview"; a released one is not the same thing.
    assert find_model({"Model": "Quick 5 Preview"}, keys)[0] == "lab-quick"
    assert find_model({"Model": "Steady 4 Preview"}, keys)[0] is None
    # A snapshot date the catalog does not carry lands on an undated record only.
    assert find_model({"Model": "Steady 4 1017 (high)"}, keys)[:2] == ("lab-steady", "high")
    assert find_model({"Model": "Steady-4-20261017"}, keys)[0] == "lab-steady"
