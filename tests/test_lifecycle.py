from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

from llm_hub.catalog.lifecycle import effective_status, load_lifecycle_files
from llm_hub.database import SessionLocal
from llm_hub.pipeline.release_watch import find_new_models, normalize, run_watch

NOW = datetime(2026, 12, 24, tzinfo=UTC)


def at(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def test_status_follows_recorded_dates_and_never_revives() -> None:
    assert effective_status("active", None, None, NOW) == "active"
    assert effective_status("active", at("2026-10-14"), at("2027-01-14"), NOW) == "deprecated"
    assert effective_status("deprecated", at("2026-10-14"), at("2026-12-01"), NOW) == "retired"
    assert effective_status("active", at("2027-03-01"), at("2027-06-01"), NOW) == "active"
    assert effective_status("retired", None, None, NOW) == "retired"


def test_lifecycle_notices_cite_official_pages() -> None:
    documents = load_lifecycle_files()
    assert {item["provider"] for item in documents} >= {"anthropic", "openai", "google"}
    for document in documents:
        assert document["source"]["url"].startswith("https://")
        assert document["notices"]


def test_retired_models_leave_default_lists_and_name_a_replacement(client: TestClient) -> None:
    profile = client.get("/v1/models/claude-3-7-sonnet-20250219/profile").json()
    assert profile["lifecycle"]["status"] == "retired"
    assert profile["lifecycle"]["retirement_at"].startswith("2026-02-19")
    assert profile["lifecycle"]["replaced_by"] == "claude-sonnet-5-5"

    deprecated = client.get("/v1/models/gpt-4.1/profile").json()
    assert deprecated["lifecycle"]["status"] == "deprecated"
    assert deprecated["lifecycle"]["replaced_by"] == "gpt-6-luna"

    listed = client.get("/v1/models", params={"provider": "anthropic", "include_stale": "false"})
    assert all(not item["archived"] for item in listed.json()["data"])
    everything = client.get("/v1/models", params={"provider": "anthropic", "limit": 50}).json()
    assert any(item["status"] == "retired" and item["archived"] for item in everything["data"])

    picks = client.get(
        "/v1/recommendations", params={"provider": "openai", "include_stale": "true", "limit": 20}
    ).json()["data"]
    assert picks and all(item["name"] not in {"GPT-4.1", "o3"} for item in picks)

    page = client.get("/models/openai-gpt-4-1")
    assert "已宣布废弃" in page.text and "/models/openai-gpt-6-luna" in page.text
    retired = client.get("/models/anthropic-claude-3-7-sonnet-20250219")
    assert "已停止提供" in retired.text

    events = client.get("/v1/changes", params={"event_type": "lifecycle_changed", "limit": 50})
    assert len(events.json()["data"]) >= 10


def test_watch_normalizes_ids_and_reports_only_recent_unknown_models() -> None:
    assert normalize("anthropic/claude-opus-5.6") == normalize("claude-opus-5-6")
    assert normalize("openai/gpt-4o-2024-08-06") == normalize("gpt-4o")
    assert normalize("google/gemini-3.8-flash:free") == normalize("gemini-3.8-flash")

    recent = int(at("2026-12-20").timestamp())
    feed = [
        {"id": "anthropic/claude-opus-5.6", "name": "Claude Opus 5.6", "created": recent},
        {"id": "openai/gpt-7-nova", "name": "GPT-7 Nova", "created": recent},
        {"id": "openai/gpt-7-nova:free", "name": "GPT-7 Nova (free)", "created": recent},
        {"id": "~openai/gpt-latest", "name": "alias", "created": recent},
        {"id": "unwatched/some-model", "name": "Other", "created": recent},
        {"id": "x-ai/grok-9", "name": "Grok 9", "created": int(at("2026-01-01").timestamp())},
        {"id": "google/no-date", "name": "No date"},
    ]
    found = find_new_models(feed, {normalize("claude-opus-5-6")}, NOW, 60)
    assert found == [
        {
            "provider": "openai",
            "id": "openai/gpt-7-nova",
            "name": "GPT-7 Nova",
            "created": "2026-12-20",
        }
    ]


def test_watch_report_lists_releases_reverification_and_retirements(client: TestClient) -> None:
    feed = [{"id": "openai/gpt-7-nova", "name": "GPT-7 Nova", "created": int(NOW.timestamp())}]
    with SessionLocal() as session:
        report = run_watch(session, feed=feed, now=NOW)
        later = run_watch(session, feed=[], now=at("2027-03-01"))
        session.rollback()

    assert [item["id"] for item in report.new_models] == ["openai/gpt-7-nova"]
    assert {item["model"] for item in report.retiring} >= {"gpt-4.1", "gpt-4o-2024-08-06"}
    assert report.reverify == [] and report.has_findings
    markdown = report.as_markdown()
    assert "`openai/gpt-7-nova`" in markdown and "gpt-6-luna" in markdown

    # Two months on: the deprecated models are retired by date and the flagships are due.
    assert {(item.model, item.current) for item in later.transitions} >= {("gpt-4.1", "retired")}
    assert any(item["provider"] == "openai" for item in later.reverify)


def test_watch_lists_measured_models_the_catalog_lacks(client: TestClient) -> None:
    document = {
        "source": {"name": "Epoch AI Benchmarking Hub"},
        "leads": [
            {
                "model": "Brand New",
                "organization": "Newcomer",
                "released": "2026-12-01",
                "score": 150.0,
            },
            {
                "model": "Stronger New",
                "organization": "Newcomer",
                "released": "2026-12-02",
                "score": 170.0,
            },
            {
                "model": "GPT-6.3 Astra",
                "organization": "OpenAI",
                "released": "2026-12-11",
                "score": 174.0,
            },
        ],
    }
    with (
        SessionLocal() as session,
        patch("llm_hub.pipeline.release_watch.load_measurement_files", return_value=[document]),
    ):
        report = run_watch(session, offline=True)
        session.rollback()
    # Highest index first; a model the catalog already has is not reported.
    assert [item["model"] for item in report.measured_missing] == ["Stronger New", "Brand New"]
    assert (
        report.has_findings
        and "| Newcomer | Stronger New | 2026-12-02 | 170.0 |" in report.as_markdown()
    )


def test_maintenance_gate_only_allows_data_files() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parent.parent / "scripts" / "maintenance_gate.py"
    spec = importlib.util.spec_from_file_location("maintenance_gate", path)
    assert spec and spec.loader
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)

    assert (
        gate.disallowed(
            [
                "src/llm_hub/data/flagships/openai.json",
                "src/llm_hub/data/lifecycle/google.json",
                "docs/evolution-log.md",
                "worklist.json",
            ]
        )
        == []
    )
    assert gate.disallowed(
        [
            "src/llm_hub/data/flagships/openai.json",
            "src/llm_hub/catalog/engine.py",
            "src/llm_hub/data/measurements/epoch.json",
            ".github/workflows/ci.yml",
            "src/llm_hub/data/flagships/nested/x.json",
        ]
    ) == [
        ".github/workflows/ci.yml",
        "src/llm_hub/catalog/engine.py",
        "src/llm_hub/data/flagships/nested/x.json",
        "src/llm_hub/data/measurements/epoch.json",
    ]
    runbook = (Path(__file__).parent.parent / "ops" / "data-maintenance.md").read_text("utf-8")
    assert "scripts/maintenance_gate.py" in runbook
    assert all(rule in runbook for rule in gate.ALLOWED)


def test_a_notice_can_carry_the_price_the_provider_still_publishes(client: TestClient) -> None:
    """Without the old price a migration brief cannot say what the move costs."""
    leaving = client.get("/v1/models/gpt-4.1/profile").json()
    assert leaving["pricing"]["input"] == 2 and leaving["pricing"]["output"] == 8
    assert leaving["pricing"]["source_url"].startswith("https://developers.openai.com/")
    brief = client.get("/v1/check", params={"model": "gpt-4.1"}).json()["migration"]
    assert brief["price"]["from"] == {"currency": "USD", "input": 2.0, "output": 8.0}
    assert brief["price"]["input_factor"] and brief["cost"]["factor"]
    assert {"price", "cost"} & {line["code"] for line in brief["brief"]}
    # A curated profile keeps its own price: notices only fill gaps.
    for document in load_lifecycle_files():
        for notice in document["notices"]:
            if notice.get("price"):
                assert document["price_source"]["url"].startswith("https://")
                assert notice["status"] in {"deprecated", "retired"}
