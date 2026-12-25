from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from llm_hub.catalog.flagships import load_flagship_files
from llm_hub.catalog.intel import freshness
from llm_hub.catalog.strength_rules import LONG_CONTEXT_TOKENS
from llm_hub.domain.strengths import DIMENSIONS, interpret_task


def test_flagship_files_cite_https_sources_in_both_languages() -> None:
    documents = load_flagship_files()
    assert len(documents) >= 10
    for document in documents:
        for source in document["sources"].values():
            assert urlsplit(source["url"]).scheme == "https"
            assert source["kind"] in {"official", "official_channel", "independent"}
        for model in document["models"]:
            assert model["summary"]["en"] and model["summary"]["zh"]
            for strength in model.get("strengths", []):
                assert strength["en"] and strength["zh"]
            for result in model.get("benchmarks", []):
                kind = document["sources"][result["source"]]["kind"]
                assert (result["reported_by"] == "independent") == (kind == "independent")


def test_task_text_maps_to_strengths_deterministically() -> None:
    assert interpret_task("refactor a large codebase with an agent") == [
        "coding",
        "agentic",
        "long_context",
    ]
    assert interpret_task("便宜的批量分类") == ["high_volume", "cost_efficiency"]
    assert interpret_task("hello") == []


def test_freshness_states_follow_verification_age() -> None:
    now = datetime(2026, 12, 24, tzinfo=UTC)
    assert freshness(now - timedelta(days=10), now)["state"] == "fresh"
    assert freshness(now - timedelta(days=200), now)["state"] == "aging"
    assert freshness(now - timedelta(days=400), now)["state"] == "stale"
    assert freshness(None, now)["state"] == "unverified"


def test_strength_taxonomy_lists_every_dimension(client: TestClient) -> None:
    payload = client.get("/v1/strengths").json()
    assert [item["id"] for item in payload["dimensions"]] == list(DIMENSIONS)
    assert {item["id"] for item in payload["bases"]} == {
        "benchmark",
        "provider_declared",
        "rule_derived",
    }
    coding = next(item for item in payload["dimensions"] if item["id"] == "coding")
    assert coding["model_count"] > 0
    assert (
        client.get("/v1/strengths", params={"lang": "zh"}).json()["dimensions"][1]["label"]
        == "代码工程"
    )


def test_profile_resolves_api_ids_and_cites_every_strength(client: TestClient) -> None:
    response = client.get("/v1/models/gpt-6.3-astra/profile")
    assert response.status_code == 200
    profile = response.json()
    assert profile["slug"] == "openai-gpt-6-3-astra"
    assert profile["call"][0]["api_model_id"] == "gpt-6.3-astra"
    assert profile["limits"] == {"context_window": 1_050_000, "max_output_tokens": 128_000}
    assert profile["pricing"]["input"] == 8 and profile["pricing"]["tier_count"] == 2
    assert profile["freshness"]["state"] == "fresh"
    bases = {(item["dimension"], item["basis"]) for item in profile["strengths"]}
    assert ("coding", "provider_declared") in bases
    assert ("overall_intelligence", "benchmark") in bases
    assert ("long_context", "rule_derived") in bases
    assert ("multimodal", "rule_derived") in bases
    for item in profile["strengths"]:
        assert item["evidence_url"].startswith("https://") and item["summary"]
    assert profile["strengths"][0]["basis"] == "benchmark"  # strongest evidence first
    assert {item["reported_by"] for item in profile["benchmarks"]} == {"independent"}

    assert client.get("/v1/models/nope/profile").status_code == 404


def test_rule_derived_strengths_state_their_threshold(client: TestClient) -> None:
    profile = client.get("/v1/models/deepseek-flash/profile").json()
    derived = {
        item["dimension"]: item["summary"]
        for item in profile["strengths"]
        if item["basis"] == "rule_derived"
    }
    assert f"{LONG_CONTEXT_TOKENS:,}" in derived["long_context"]
    assert "0.15" in derived["cost_efficiency"] and "0.5 / 2.5" in derived["cost_efficiency"]
    assert "self_hosting" in derived

    legacy = client.get("/v1/models/gpt-4.1/profile").json()
    assert legacy["freshness"]["state"] == "stale"
    assert {item["basis"] for item in legacy["strengths"]} == {"rule_derived"}


def test_recommendations_rank_by_evidence_and_respect_constraints(client: TestClient) -> None:
    payload = client.get(
        "/v1/recommendations", params={"strength": "overall_intelligence", "limit": 3}
    ).json()
    assert [item["name"] for item in payload["data"]] == [
        "GPT-6.3 Astra",
        "Claude Fable 5.2",
        "Gemini 4 Neon",
    ]
    assert "No proprietary score" in payload["method"]

    # With nothing requested, only the independent general index breaks ties: a
    # vendor-run score on a different benchmark must not lift a model to the top.
    default = client.get("/v1/recommendations", params={"limit": 3}).json()
    assert [item["name"] for item in default["data"]] == [
        "GPT-6.3 Astra",
        "Claude Fable 5.2",
        "Gemini 4 Neon",
    ]

    task = client.get(
        "/v1/recommendations", params={"task": "cheap image classification", "limit": 20}
    ).json()
    assert task["query"]["interpreted_from_task"] == ["vision", "high_volume", "cost_efficiency"]
    assert task["data"][0]["missing"] == []
    assert all(item["freshness"]["state"] != "stale" for item in task["data"])

    constrained = client.get(
        "/v1/recommendations",
        params={"strength": "coding", "open_weights": "true", "min_context": 1_000_000, "limit": 20},
    ).json()
    # Checked as properties, not a fixed list: new models must not break this test.
    assert constrained["data"]
    for item in constrained["data"]:
        assert item["limits"]["context_window"] >= 1_000_000
        assert "coding" in {claim["dimension"] for claim in item["matched"]}
        profile = client.get(f"/v1/models/{item['slug']}/profile").json()
        assert profile["distribution"]["weight_access"] == "open"

    priced = client.get("/v1/recommendations", params={"max_input_price": 0.2, "limit": 20}).json()
    assert priced["data"]
    assert all(item["pricing"]["input"] <= 0.2 for item in priced["data"])

    # Records nobody has re-verified within a year are left out unless asked for.
    everything = client.get(
        "/v1/recommendations", params={"include_stale": "true", "limit": 20}
    ).json()["data"]
    default = client.get("/v1/recommendations", params={"limit": 20}).json()["data"]
    assert all(item["freshness"]["state"] != "stale" for item in default)
    assert len(everything) >= len(default)

    assert client.get("/v1/recommendations", params={"strength": "magic"}).status_code == 422


def test_comparison_builds_a_strength_matrix(client: TestClient) -> None:
    payload = client.get(
        "/v1/comparisons", params={"models": "gpt-6.2-sol,claude-sonnet-5-6,missing-model"}
    ).json()
    assert [item["name"] for item in payload["models"]] == ["GPT-6.2 Sol", "Claude Sonnet 5.6"]
    assert payload["not_found"] == ["missing-model"]
    speed = next(row for row in payload["strength_matrix"] if row["dimension"] == "speed")
    assert speed["models"]["openai-gpt-6-2-sol"] is None
    assert speed["models"]["anthropic-claude-sonnet-5-6"]["basis"] == "provider_declared"

    assert client.get("/v1/comparisons", params={"models": "gpt-6.2-sol"}).status_code == 422


def test_model_cards_and_version_list_expose_strengths(client: TestClient) -> None:
    cards = client.get(
        "/v1/models", params={"strength": "self_hosting", "include_stale": "false", "limit": 50}
    ).json()["data"]
    assert cards
    for item in cards:
        assert item["weight_access"] == "open"
        assert "self_hosting" in {claim["dimension"] for claim in item["strengths"]}

    versions = client.get(
        "/v1/model-versions", params={"strength": "computer_use", "limit": 50}
    ).json()["data"]
    assert all(
        "computer_use" in {claim["dimension"] for claim in item["strengths"]} for item in versions
    )
    terra = next(item for item in versions if item["display_name"] == "GPT-6.1 Terra")
    assert {"dimension": "computer_use", "label": "Computer use", "basis": "provider_declared"} in (
        terra["strengths"]
    )
    assert terra["freshness"]["state"] == "fresh"


def test_pagination_reaches_versions_without_a_release_date(client: TestClient) -> None:
    seen: list[str] = []
    cursor = None
    while True:
        params = {"limit": 25, "sort": "-release_date"}
        if cursor:
            params["cursor"] = cursor
        payload = client.get("/v1/model-versions", params=params).json()
        seen += [item["id"] for item in payload["data"]]
        cursor = payload["page"]["next_cursor"]
        if not cursor:
            break
    total = client.get("/v1/health").json()["model_versions"]
    assert len(seen) == len(set(seen)) == total


def test_model_pages_render_profiles_and_comparisons(client: TestClient) -> None:
    page = client.get("/models/anthropic-claude-opus-5-6")
    assert page.status_code == 200
    assert "Claude Opus 5.6" in page.text and "global.anthropic.claude-opus-5-6" in page.text
    assert "mark-provider_declared" in page.text and "mark-rule_derived" in page.text

    by_api_id = client.get("/models/claude-opus-5-6", follow_redirects=False)
    assert by_api_id.status_code == 307
    assert by_api_id.headers["location"] == "/models/anthropic-claude-opus-5-6"

    # Any record last verified more than a year ago carries the notice, whichever it is.
    listed = client.get("/v1/catalog").json()["models"]
    outdated = next(
        item for item in listed if item["fresh"] == "stale" and item["status"] == "active"
    )
    assert "超过一年没有重新核验" in client.get(f"/models/{outdated['slug']}").text

    compare = client.get("/compare", params={"models": "gpt-6.2-sol,grok-4.7"})
    assert compare.status_code == 200
    assert "GPT-6.2 Sol" in compare.text and "Grok 4.7" in compare.text

    missing = client.get("/models/not-a-model", headers={"Accept": "text/html"})
    assert missing.status_code == 404 and "没有这个页面" in missing.text

    llms = client.get("/llms.txt")
    assert llms.status_code == 200 and "/mcp" in llms.text and "recommend_models" in llms.text
