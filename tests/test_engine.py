import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from llm_hub.catalog import engine

WORKLOAD = {
    "input_tokens": 300_000,
    "output_tokens": 2_000,
    "requests": 50_000,
    "cached_fraction": 0.4,
}
CASES: list[dict[str, Any]] = [
    {
        "kind": "decide",
        "wanted": ["coding", "agentic"],
        "priority": "quality",
        "constraints": {},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["coding", "agentic"],
        "priority": "balanced",
        "constraints": {},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["coding", "agentic"],
        "priority": "budget",
        "constraints": {},
        "workload": WORKLOAD,
    },
    {"kind": "decide", "wanted": [], "priority": "quality", "constraints": {}, "workload": None},
    {
        "kind": "decide",
        "wanted": ["vision", "cost_efficiency"],
        "priority": "budget",
        "constraints": {"inputs": ["image"]},
        "workload": WORKLOAD,
    },
    {
        "kind": "decide",
        "wanted": ["reasoning", "agentic", "writing"],
        "priority": "balanced",
        "constraints": {},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["coding"],
        "priority": "balanced",
        "constraints": {"open_weights": True, "min_context": 1_000_000},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["coding"],
        "priority": "budget",
        "constraints": {"provider": "nobody"},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["long_context"],
        "priority": "budget",
        "constraints": {"max_input_price": 0.2, "include_stale": True},
        "workload": None,
    },
    {"kind": "rank", "wanted": ["overall_intelligence"], "constraints": {}},
    {"kind": "rank", "wanted": ["speed", "high_volume"], "constraints": {}},
    {"kind": "rank", "wanted": [], "constraints": {"include_stale": True}},
    {"kind": "cost", "wanted": [], "workload": WORKLOAD},
    {
        "kind": "cost",
        "wanted": ["coding"],
        "workload": {
            "input_tokens": 1000,
            "output_tokens": 100,
            "requests": 1,
            "cached_fraction": 0,
        },
    },
    {"kind": "team", "constraints": {}, "priority": None},
    {"kind": "team", "constraints": {"open_weights": True}, "priority": "budget"},
    {"kind": "check", "model": "gpt-4.1"},
    {"kind": "check", "model": "claude-3-7-sonnet"},
    {"kind": "check", "model": "anthropic/claude-opus-5.6"},
    {"kind": "check", "model": "not-a-model"},
    {"kind": "lifecycle"},
]


def run_python(catalog: dict[str, Any], case: dict[str, Any]) -> Any:
    models, today = catalog["models"], catalog["today"]
    kind = case["kind"]
    if kind == "decide":
        return engine.decide(
            models, case["wanted"], today, case["priority"], case["constraints"], case["workload"]
        )
    if kind == "rank":
        return [
            [entry["model"]["slug"], entry["weight"]]
            for entry in engine.rank(models, case["wanted"], case["constraints"])
        ]
    if kind == "cost":
        return [
            [row["model"]["slug"], row["cost"]]
            for row in engine.cost_table(models, case["workload"], today, case["wanted"])
        ]
    if kind == "team":
        return engine.plan_team(
            models, catalog["roles"], today, case["constraints"], None, case["priority"]
        )
    if kind == "check":
        return engine.check(models, case["model"], today)
    return engine.lifecycle_calendar(models, today)


def assert_same(left: Any, right: Any, path: str = "") -> None:
    if isinstance(left, float) or isinstance(right, float):
        assert left == pytest.approx(right, rel=1e-9, abs=1e-12), path
    elif isinstance(left, dict):
        assert isinstance(right, dict) and left.keys() == right.keys(), path
        for key in left:
            assert_same(left[key], right[key], f"{path}.{key}")
    elif isinstance(left, list):
        assert isinstance(right, list) and len(left) == len(right), path
        for position, (a, b) in enumerate(zip(left, right, strict=True)):
            assert_same(a, b, f"{path}[{position}]")
    else:
        assert left == right, path


@pytest.fixture(scope="module")
def catalog(client: TestClient) -> dict[str, Any]:
    return client.get("/v1/catalog").json()


def test_decisions_follow_the_stated_rule(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    quality = engine.decide(models, ["coding", "agentic"], today, "quality")
    balanced = engine.decide(models, ["coding", "agentic"], today, "balanced")
    budget = engine.decide(models, ["coding", "agentic"], today, "budget")
    assert quality["coverage"] == balanced["coverage"] == "full"
    assert [reason["code"] for reason in quality["reasons"]][0] == "strongest_evidence"
    # Balanced never pays more than quality; budget never pays more than balanced.
    costs = [item["pick"]["cost"]["monthly_usd"] for item in (quality, balanced, budget)]
    assert costs[0] >= costs[1] >= costs[2]
    # Fallbacks always come from other providers, and never repeat one.
    for decision in (quality, balanced, budget):
        providers = [
            decision["pick"]["provider"],
            *[item["provider"] for item in decision["fallbacks"]],
        ]
        assert len(providers) == len(set(providers))
    assert quality["workload_is_reference"] and quality["workload"] == engine.REFERENCE_WORKLOAD

    nothing = engine.decide(models, ["coding"], today, "budget", {"provider": "nobody"})
    assert nothing["pick"] is None and nothing["reasons"] == [{"code": "no_candidates"}]
    partial = engine.decide(models, ["reasoning", "agentic", "writing"], today)
    assert partial["coverage"] == "partial" and partial["reasons"][0]["code"] == "partial_coverage"


def test_cost_uses_the_tier_that_applies(catalog: dict[str, Any]) -> None:
    astra = engine.resolve(catalog["models"], "gpt-6.3-astra")
    small = engine.estimate_cost(
        astra,
        {"input_tokens": 1_000_000, "output_tokens": 0, "requests": 1, "cached_fraction": 0},
        "2026-12-24",
    )
    assert small["tier"] == "long_context" and small["monthly"] == pytest.approx(16)
    short = engine.estimate_cost(
        astra,
        {"input_tokens": 100_000, "output_tokens": 10_000, "requests": 10, "cached_fraction": 0.5},
        "2026-12-24",
    )
    assert short["tier"] == "standard"
    assert short["monthly"] == pytest.approx(10 * (0.1 * (0.5 * 8 + 0.5 * 0.4) + 0.01 * 40))

    flash = engine.resolve(catalog["models"], "gemini-3.8-flash")
    load = {"input_tokens": 1_000_000, "output_tokens": 0, "requests": 1, "cached_fraction": 0}
    assert engine.estimate_cost(flash, load, "2026-12-24")["monthly"] == pytest.approx(0.75)
    assert engine.estimate_cost(flash, load, "2027-01-02")["monthly"] == pytest.approx(1.5)

    qwen = engine.estimate_cost(engine.resolve(catalog["models"], "qwen4-max"), load, "2026-12-24")
    assert qwen["currency"] == "CNY" and qwen["monthly_usd"] == pytest.approx(10 / 7)
    assert "converted" in qwen["notes"]
    assert (
        engine.estimate_cost(engine.resolve(catalog["models"], "glm-5.4"), load, "2026-12-24")
        is None
    )


def test_check_resolves_aliases_and_names_replacements(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    deprecated = engine.check(models, "gpt-4o", today)
    assert deprecated["verdict"] == "deprecated" and deprecated["callable"]
    assert deprecated["replacement"]["id"] == "gpt-6-luna" and deprecated["days_left"] > 0
    assert deprecated["alternatives"]["pick"]["slug"] != deprecated["model"]["slug"]
    retired = engine.check(models, "Claude 3.7 Sonnet", today)
    assert retired["verdict"] == "retired" and not retired["callable"]
    assert retired["replaced_by"] == "claude-sonnet-5-5" and retired["replacement"] is None
    assert engine.check(models, "anthropic/claude-opus-5.6", today)["verdict"] == "current"
    assert engine.check(models, "zzz", today) == {
        "query": "zzz",
        "found": False,
        "verdict": "unknown",
    }


def test_browser_engine_matches_python(catalog: dict[str, Any], tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps({"catalog": catalog, "cases": CASES}), encoding="utf-8")
    script = Path(__file__).with_name("engine_parity.js")
    done = subprocess.run(
        [node, str(script), str(cases_file)], capture_output=True, text=True, check=True
    )
    browser = json.loads(done.stdout)
    for case, theirs in zip(CASES, browser, strict=True):
        ours = json.loads(json.dumps(run_python(catalog, case)))
        assert_same(ours, theirs, case["kind"])


def test_decision_endpoints_explain_themselves(client: TestClient) -> None:
    decision = client.get(
        "/v1/decisions", params={"task": "写代码的智能体", "priority": "quality", "lang": "zh"}
    ).json()
    assert decision["interpreted_from_task"] == ["coding", "agentic"]
    assert decision["pick"]["name"] and decision["rule"] and decision["explanation"]
    assert decision["pick"]["matched"][0]["evidence_url"].startswith("https://")

    costs = client.get(
        "/v1/costs", params={"input_tokens": 2000, "output_tokens": 500, "requests": 1000}
    ).json()
    monthly = [row["cost"]["monthly_usd"] for row in costs["data"]]
    assert monthly == sorted(monthly) and costs["total"] >= len(monthly) > 3

    team = client.get("/v1/teams", params={"roles": "planner,coder,extractor"}).json()
    assert set(team["routing"]["routes"]) == {"planner", "coder", "extractor"}
    assert team["routing"]["routes"]["extractor"]["model"]
    assert client.get("/v1/teams", params={"roles": "wizard"}).status_code == 422

    checked = client.get("/v1/check", params={"model": "gpt-4.1", "lang": "zh"}).json()
    assert checked["verdict"] == "deprecated" and "废弃" in checked["message"]
    calendar = client.get("/v1/lifecycle").json()["data"]
    assert calendar[0]["days_left"] >= 0 and any(row["status"] == "retired" for row in calendar)

    for path in ("/cost", "/team", "/lifecycle"):
        assert client.get(path).status_code == 200
