"""Arena's open leaderboard dataset: preference ratings and the agent index."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from llm_hub.catalog.measurements import apply_measurements
from llm_hub.catalog.strength_rules import benchmark_strengths, refresh_derived_strengths
from llm_hub.database import SessionLocal
from llm_hub.domain.strengths import BENCHMARKS, DIMENSIONS
from llm_hub.pipeline import arena

TODAY = date(2026, 12, 25)


def row(name: str, rating: float, published: str = "2026-12-22", **extra: Any) -> dict[str, Any]:
    return {
        "model_name": name,
        "organization": "x",
        "rating": rating,
        "category": "overall",
        "leaderboard_publish_date": published,
        **extra,
    }


def tables() -> dict[str, list[dict[str, Any]]]:
    return {
        "search": [
            row("GPT-6.2 Sol (Max)", 1179.15),
            row("GPT-6.2 Sol (Search)", 1201.44),
            row("Claude Opus 5.6 (High)", 1238.3),
            row("Claude Opus 5.6 (High)", 1400.0, published="2026-11-19"),
            row("Claude Opus 5.6 (High)", 1500.0, category="chat"),
            row("Somebody Else 9", 1300.0),
            row("Gemini 4 Neon", None),
        ],
        "vision": [row("DeepSeek-V4.1-Flash-20261017 (Max)", 1277.86)],
        "webdev": [],
        "agent_capability": [
            {
                "model_name": "Claude Fable 5.2 (Max)",
                "index_score": 1448.5,
                "category": "overall",
                "leaderboard_publish_date": "2026-12-22",
            }
        ],
    }


@pytest.fixture(scope="module")
def models(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/v1/catalog").json()["models"]


def results(document: dict[str, Any], benchmark: str) -> dict[str, dict[str, Any]]:
    return {item["model"]: item for item in document["results"] if item["benchmark"] == benchmark}


def test_only_the_latest_overall_publication_counts(models: list[dict[str, Any]]) -> None:
    document = arena.build_document(tables(), models, TODAY)
    search = results(document, "arena-search")
    assert set(search) == {"openai-gpt-6-2-sol", "anthropic-claude-opus-5-6"}
    # The older publication and the other category are ignored.
    assert search["anthropic-claude-opus-5-6"]["score"] == 1238.3
    # A model keeps its best setting, and the setting is recorded.
    assert search["openai-gpt-6-2-sol"]["score"] == 1201.4
    assert search["openai-gpt-6-2-sol"]["setting"] == "search"
    assert search["openai-gpt-6-2-sol"]["arena_model"] == "GPT-6.2 Sol (Search)"
    coverage = document["coverage"]["arena-search"]
    assert coverage == {"rows": 5, "matched_rows": 3, "published": "2026-12-22", "models": 2}
    assert document["coverage"]["arena-webdev"]["models"] == 0
    assert document["source"]["license"] == "CC BY 4.0" and document["external_sources"] == {}


def test_subsets_with_another_score_column_are_read(models: list[dict[str, Any]]) -> None:
    agents = results(arena.build_document(tables(), models, TODAY), "arena-agent-index")
    assert agents["anthropic-claude-fable-5-2"]["score"] == 1448.5
    assert agents["anthropic-claude-fable-5-2"]["setting"] == "max"


def test_a_snapshot_date_arena_adds_does_not_block_the_match(models: list[dict[str, Any]]) -> None:
    vision = results(arena.build_document(tables(), models, TODAY), "arena-vision")
    assert list(vision) == ["deepseek-deepseek-flash"]
    # A dated name never lands on a record that carries a different snapshot date.
    other = {"vision": [row("gpt-4o-2024-05-13", 1200.0)]}
    assert not arena.build_document(other, models, TODAY)["results"]


def test_a_board_that_lost_every_model_is_not_written(
    models: list[dict[str, Any]], tmp_path: Path
) -> None:
    path = tmp_path / "arena.json"
    document = arena.build_document(tables(), models, TODAY)
    assert arena.emptied(document, path) == []
    previous = {"coverage": {"arena-search": {"models": 12}, "arena-vision": {"models": 1}}}
    path.write_text(json.dumps(previous), encoding="utf-8")
    assert arena.emptied(document, path) == []
    empty = arena.build_document({}, models, TODAY)
    assert arena.emptied(empty, path) == ["arena-search"]


def test_rows_are_read_page_by_page_from_the_fixed_host() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        offset = int(request.url.params["offset"])
        batch = [{"row_idx": index, "row": {"n": index}} for index in range(offset, offset + 100)]
        return httpx.Response(200, json={"rows": batch[: 250 - offset], "num_rows_total": 250})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rows = arena.fetch_rows("vision", client=client)
    assert [item["n"] for item in rows] == list(range(250))
    assert [item["offset"] for item in seen] == ["0", "100", "200"]
    assert seen[0]["dataset"] == arena.DATASET and seen[0]["split"] == "latest"

    def moved(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://elsewhere.example/rows"})

    with httpx.Client(transport=httpx.MockTransport(moved)) as client:
        with pytest.raises(arena.ArenaUnavailable):
            arena.fetch_rows("vision", client=client)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        with pytest.raises(arena.ArenaUnavailable, match="503"):
            arena.fetch_rows("vision", client=client)


def test_every_board_has_a_benchmark_that_says_what_the_number_is() -> None:
    for board in arena.BOARDS:
        benchmark = BENCHMARKS[board.benchmark]
        assert benchmark.method in {"preference", "usage"}
        assert benchmark.dimension in DIMENSIONS
        assert "CC BY 4.0" in benchmark.description_en
        assert benchmark.publisher == "Arena"
    assert {item.method for item in BENCHMARKS.values()} <= {"task", "preference", "usage"}
    assert arena.describe(tables()).count("arena/") == len(arena.BOARDS)


def test_preference_ratings_become_claims_that_say_so(models: list[dict[str, Any]]) -> None:
    current = [model["slug"] for model in models if not model["archived"]][:6]
    document = {
        "source": arena.SOURCE,
        "external_sources": {},
        "retrieved_at": TODAY.isoformat(),
        "results": [
            {"model": slug, "benchmark": "arena-search", "score": 1300.0 - place, "setting": ""}
            for place, slug in enumerate(current)
        ],
    }
    with SessionLocal() as session:
        assert apply_measurements(session, [document]) == len(current)
        refresh_derived_strengths(session)
        session.flush()
        from llm_hub.catalog.intel import IntelService

        entry = next(
            model for model in IntelService(session).catalog()["models"] if model["slug"] == current[0]
        )
        session.rollback()
    claim = next(
        item
        for item in entry["strengths"]
        if item["dimension"] == "web_research" and item["basis"] == "benchmark"
    )
    assert "Search Arena" in claim["summary"]["zh"] and "不是任务正确率" in claim["summary"]["zh"]
    assert "not task accuracy" in claim["summary"]["en"]
    assert claim["source_name"] == arena.SOURCE["name"]


def test_a_task_measurement_words_the_claim_when_both_place() -> None:
    from decimal import Decimal
    from types import SimpleNamespace

    def result(model: str, benchmark: str, score: int) -> Any:
        return SimpleNamespace(
            model_version_id=model,
            benchmark_id=benchmark,
            score=Decimal(score),
            setting="",
            evidence_url="https://example.test",
            source_name="x",
        )

    models = ["a", "b", "c"]
    for order in (("arena-webdev", "mirrorcode"), ("mirrorcode", "arena-webdev")):
        rows = [result(model, name, 90 - place) for name in order for place, model in enumerate(models)]
        claim = benchmark_strengths(rows)["a:coding"]
        assert "MirrorCode" in claim.en and "preference" not in claim.en


def test_strong_models_the_catalog_lacks_are_reported_once(models: list[dict[str, Any]]) -> None:
    extra = tables()
    extra["vision"] += [row("Somebody Else 9 (Max)", 1500.0), row("Somebody Else 9", 1400.0)]
    leads = arena.build_document(extra, models, TODAY)["leads"]
    assert [(item["model"], item["source"]) for item in leads] == [("Somebody Else 9", "arena-search")]
    assert leads[0]["score"] == 1300.0 and leads[0]["released"] == "2026-12-22"
    # A name far down a long board is not a lead.
    long_board = {"search": [row(f"Known Unknown {n}", 2000.0 - n) for n in range(40)]}
    found = arena.build_document(long_board, models, TODAY)["leads"]
    assert len(found) == arena.LEAD_RANKS and found[0]["model"] == "Known Unknown 0"
