import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from llm_hub.catalog import engine
from llm_hub.domain.strengths import interpret_task

WORKLOAD = {
    "input_tokens": 300_000,
    "output_tokens": 2_000,
    "requests": 50_000,
    "cached_fraction": 0.4,
}
REVIEW_IDS = [
    "gpt-4.1",
    "o3",
    "claude-sonnet-5-6",
    "gpt-6.2-sol",
    "GPT-6.2 Sol",
    "deepseek-v4-pro",
    "mistral-large-4-0",
    "not-a-model",
]


def event(kind: str, slug: str, date: str, identity: str) -> dict[str, Any]:
    return {
        "id": identity,
        "date": date,
        "type": kind,
        "model": {"id": slug, "slug": slug, "name": slug, "provider": "", "provider_name": ""},
        "before": None,
        "after": None,
        "summary": {"en": f"{kind} on {date}", "zh": f"{date} {kind}"},
    }


REVIEW_EVENTS = [
    event("price_changed", "openai-gpt-6-2-sol", "2026-12-20", "a1"),
    event("retirement_set", "openai-gpt-4-1", "2026-12-20", "a2"),
    event("price_changed", "openai-gpt-6-2-sol", "2026-11-02", "a3"),
    event("model_added", "openai-gpt-6-3-astra", "2026-12-22", "a4"),
    event("model_added", "google-gemini-4-neon", "2026-12-22", "a5"),
    event("model_added", "openai-gpt-6-2-sol", "2026-12-21", "a6"),
    event("context_changed", "xai-grok-4-7", "2026-12-23", "a7"),
]

ROUTE_POOL = [
    "claude-fable-5-2",
    "claude-sonnet-5-6",
    "gpt-6.2-sol",
    "gemini-4-neon",
    "deepseek-v4-pro",
    "mistral-large-4-0",
]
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
    {
        "kind": "team",
        "constraints": {
            "only": ["openai-gpt-6-2-sol", "anthropic-claude-haiku-5-5", "openai-gpt-6-luna"]
        },
        "priority": None,
    },
    *[
        {
            "kind": "route",
            "models": [
                "claude-fable-5-2",
                "anthropic/claude-sonnet-5-6",
                "gpt-6.2-sol",
                "gemini-4-neon",
                "mistral-large-4-0",
                "gpt-4.1",
                "o3",
                "made-up-model",
                "GPT-6.2 Sol",
            ],
            "wanted": ["coding", "agentic"],
            "priority": priority,
            "constraints": {},
            "workload": None,
            "diversify": True,
        }
        for priority in ("quality", "balanced", "budget")
    ],
    {
        "kind": "route",
        "models": ["claude-fable-5-2", "claude-sonnet-5-6", "claude-haiku-5-5"],
        "wanted": ["coding"],
        "priority": "quality",
        "constraints": {},
        "workload": WORKLOAD,
        "diversify": True,
    },
    {
        "kind": "route",
        "models": ["gpt-6.2-sol", "deepseek-v4-pro", "kimi-k3", "claude-fable-5-2"],
        "wanted": ["vision"],
        "priority": "budget",
        "constraints": {"inputs": ["image"], "min_context": 500000},
        "workload": None,
        "diversify": False,
    },
    {
        "kind": "route",
        "models": ["gpt-4.1", "gpt-4o"],
        "wanted": [],
        "priority": "balanced",
        "constraints": {},
        "workload": None,
        "diversify": True,
    },
    {
        "kind": "route",
        "models": ["nope", "o3"],
        "wanted": ["coding"],
        "priority": "quality",
        "constraints": {},
        "workload": None,
        "diversify": True,
    },
    # Everything behind one gateway; then two endpoints and one model that did not answer.
    {
        "kind": "route",
        "models": ROUTE_POOL,
        "wanted": ["coding"],
        "priority": "balanced",
        "constraints": {},
        "workload": None,
        "diversify": True,
        "endpoints": {name: "gateway" for name in ROUTE_POOL},
    },
    {
        "kind": "route",
        "models": ROUTE_POOL,
        "wanted": ["coding", "agentic"],
        "priority": "quality",
        "constraints": {},
        "workload": WORKLOAD,
        "diversify": True,
        "endpoints": {
            "claude-fable-5-2": "direct",
            "Claude-Sonnet-5-6": "direct",
            "gpt-6.2-sol": "gw",
        },
        "observed": {
            "gemini-4-neon": {"ok": False, "error": "HTTP 503"},
            "gpt-6.2-sol": {"ok": True},
        },
    },
    {"kind": "task", "text": "Refactor a large codebase with an autonomous agent"},
    {"kind": "task", "text": "从扫描的发票图片里抽取字段，量很大，要便宜"},
    {"kind": "task", "text": "nothing recognisable"},
    {"kind": "task", "text": "Research the web and write a report with citations"},
    {"kind": "task", "text": "Extract fields from scanned invoices, high volume, low cost"},
    {"kind": "task", "text": "summarize long PDFs, classify tickets cheaply; debugging C++ repos"},
    {
        "kind": "decide",
        "wanted": ["coding"],
        "priority": "quality",
        "constraints": {"max_monthly_usd": 20},
        "workload": None,
    },
    {
        "kind": "decide",
        "wanted": ["coding"],
        "priority": "balanced",
        "constraints": {"max_monthly_usd": 0.0001},
        "workload": WORKLOAD,
    },
    {
        "kind": "route",
        "models": ["claude-fable-5-2", "gpt-6.2-sol", "gpt-6-luna", "glm-5.4"],
        "wanted": ["coding"],
        "priority": "quality",
        "constraints": {"max_monthly_usd": 20},
        "workload": None,
        "diversify": True,
    },
    {"kind": "check", "model": "gpt-4.1"},
    {"kind": "check", "model": "claude-3-7-sonnet"},
    {"kind": "check", "model": "anthropic/claude-opus-5.6"},
    {"kind": "check", "model": "not-a-model"},
    {"kind": "lifecycle"},
    {"kind": "review", "models": REVIEW_IDS, "changes": REVIEW_EVENTS, "since": "2026-12-01"},
    {"kind": "review", "models": REVIEW_IDS, "changes": REVIEW_EVENTS, "since": None},
    {"kind": "review", "models": ["gpt-6.2-sol"], "changes": None, "since": None},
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
    if kind == "task":
        return engine.interpret_task(case["text"], catalog["task_keywords"])
    if kind == "route":
        return engine.route(
            models,
            case["models"],
            case["wanted"],
            today,
            case["priority"],
            case["constraints"],
            case["workload"],
            case["diversify"],
            case.get("endpoints"),
            case.get("observed"),
        )
    if kind == "team":
        return engine.plan_team(
            models, catalog["roles"], today, case["constraints"], None, case["priority"]
        )
    if kind == "review":
        return engine.review(models, case["models"], today, case["changes"], case["since"])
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
    assert retired["replaced_by"] == "claude-sonnet-5-5"
    # The named replacement is linked once the catalog holds it; until then it is only named.
    assert retired["replacement"] is None or retired["replacement"]["id"] == retired["replaced_by"]
    assert engine.check(models, "anthropic/claude-opus-5.6", today)["verdict"] == "current"
    assert engine.check(models, "zzz", today) == {
        "query": "zzz",
        "found": False,
        "verdict": "unknown",
    }
    # Every verdict a model in the catalog can get has a sentence in both languages.
    verdicts = {engine.check(models, model["slug"], today)["verdict"] for model in models}
    assert verdicts <= set(catalog["texts"]["verdicts"])
    assert "unknown" not in verdicts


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

    for path in ("/cost", "/team", "/route", "/lifecycle"):
        assert client.get(path).status_code == 200


def test_route_orders_only_the_models_given(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    given = [
        "claude-fable-5-2",
        "anthropic/claude-sonnet-5-6",
        "gpt-6.2-sol",
        "mistral-large-4-0",
        "gpt-4.1",
        "o3",
        "made-up-model",
        "GPT-6.2 Sol",
    ]
    route = engine.route(models, given, ["coding", "agentic"], today, "quality")
    chain = [route["primary"], *route["fallbacks"]]

    # Nothing outside the list, no usable model dropped, duplicates collapsed.
    assert {step["query"] for step in chain} == {
        "claude-fable-5-2",
        "anthropic/claude-sonnet-5-6",
        "gpt-6.2-sol",
        "mistral-large-4-0",
        "gpt-4.1",
    }
    in_service = [step for step in chain if "deprecated" not in step["flags"]]
    assert route["primary"]["evidence_weight"] == max(
        step["evidence_weight"] for step in in_service
    )
    # The first fallback changes provider; the deprecated model comes last and says so.
    assert route["fallbacks"][0]["provider"] != route["primary"]["provider"]
    assert chain[-1]["id"] == "gpt-4.1" and "deprecated" in chain[-1]["flags"]
    # What could not be used is reported with the reason.
    reasons = {item["query"]: item["reason"] for item in route["excluded"]}
    assert reasons == {"o3": "retired", "made-up-model": "unknown"}
    assert not route["warnings"] and route["suggestion"] is None

    # Budget puts the cheapest of the best-covered models first.
    cheap = engine.route(models, given, ["coding", "agentic"], today, "budget")
    steps = [cheap["primary"], *cheap["fallbacks"]]
    covered = max(len(step["matched"]) for step in steps)
    costs = [
        step["cost"]["monthly_usd"]
        for step in steps
        if step["cost"] and len(step["matched"]) == covered and "deprecated" not in step["flags"]
    ]
    assert cheap["primary"]["cost"]["monthly_usd"] == min(costs)

    # Turning diversification off gives the plain priority order.
    plain = engine.route(models, given, ["coding", "agentic"], today, "quality", None, None, False)
    weights = [step["evidence_weight"] for step in [plain["primary"], *plain["fallbacks"]][:4]]
    assert weights == sorted(weights, reverse=True)


def test_route_reports_gaps_in_the_list(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    one_provider = engine.route(
        models, ["claude-fable-5-2", "claude-sonnet-5-6", "claude-haiku-5-5"], ["coding"], today
    )
    assert [item["code"] for item in one_provider["warnings"]] == ["single_provider"]
    assert one_provider["suggestion"]["provider"] != "anthropic"
    assert all("same_provider" in step["flags"] for step in one_provider["fallbacks"])

    alone = engine.route(models, ["gpt-6.2-sol"], ["coding"], today)
    assert [item["code"] for item in alone["warnings"]] == ["no_fallback"]

    constrained = engine.route(
        models, ["gpt-6.2-sol", "deepseek-v4-pro"], [], today, "quality", {"inputs": ["image"]}
    )
    assert constrained["primary"]["id"] == "gpt-6.2-sol"
    assert constrained["excluded"][0]["unmet"] == ["inputs"]

    nothing = engine.route(models, ["nope", "o3"], ["coding"], today)
    assert nothing["primary"] is None and nothing["reasons"] == [{"code": "no_candidates"}]

    leaving = engine.route(models, ["gpt-4.1", "gpt-4o"], [], today)
    assert leaving["primary"] and leaving["reasons"][0] == {"code": "only_deprecated"}


def test_route_and_team_endpoints_use_the_callers_pool(client: TestClient) -> None:
    response = client.get(
        "/v1/routes",
        params={
            "models": "anthropic/claude-sonnet-5-6,gpt-6.2-sol,made-up,o3",
            "task": "写代码的智能体",
            "priority": "quality",
            "lang": "zh",
        },
    ).json()
    assert response["interpreted_from_task"] == ["coding", "agentic"]
    assert response["routing"]["primary"] in ("anthropic/claude-sonnet-5-6", "gpt-6.2-sol")
    assert set([response["routing"]["primary"], *response["routing"]["fallbacks"]]) == {
        "anthropic/claude-sonnet-5-6",
        "gpt-6.2-sol",
    }
    messages = {item["query"]: item["message"] for item in response["excluded"]}
    assert "已下线" in messages["o3"] and "目录里没有" in messages["made-up"]
    assert response["rule"] and response["explanation"]
    assert client.get("/v1/routes").status_code == 422
    too_many = ",".join(f"m{number}" for number in range(51))
    assert client.get("/v1/routes", params={"models": too_many}).status_code == 422

    team = client.get(
        "/v1/teams",
        params={"roles": "planner,coder,extractor", "models": "gpt-6.2-sol,claude-haiku-5-5,nope"},
    ).json()
    assert team["unresolved"] == ["nope"]
    allowed = {"gpt-6.2-sol", "claude-haiku-5-5"}
    for route in team["routing"]["routes"].values():
        assert route["model"] in allowed
        assert all(item["model"] in allowed for item in route["fallbacks"])


def test_budget_cap_and_task_interpretation(catalog: dict[str, Any], client: TestClient) -> None:
    models, today = catalog["models"], catalog["today"]
    free = engine.decide(models, ["coding"], today, "quality")
    cap = free["pick"]["cost"]["monthly_usd"] / 2
    capped = engine.decide(models, ["coding"], today, "quality", {"max_monthly_usd": cap})
    # The uncapped pick no longer fits, and everything that remains is within the budget.
    assert capped["pick"]["slug"] != free["pick"]["slug"]
    assert all(item["cost"] and item["cost"]["monthly_usd"] <= cap for item in capped["ranking"])
    assert capped["reasons"][0]["code"] == "over_budget" and capped["reasons"][0]["count"] >= 1

    nothing = engine.decide(models, ["coding"], today, "quality", {"max_monthly_usd": 0})
    assert nothing["pick"] is None and nothing["reasons"][-1] == {"code": "no_candidates"}

    route = engine.route(
        models,
        [free["pick"]["id"], capped["pick"]["id"]],
        ["coding"],
        today,
        "quality",
        {"max_monthly_usd": cap},
    )
    assert route["primary"]["slug"] == capped["pick"]["slug"]
    assert route["excluded"][0]["unmet"] == ["max_monthly_usd"]

    keywords = catalog["task_keywords"]
    assert engine.interpret_task("Refactor a big repo with an agent", keywords) == [
        "coding",
        "agentic",
    ]
    assert engine.interpret_task("zzz", keywords) == []
    # The API interprets tasks with the same vocabulary the catalog publishes.
    response = client.get(
        "/v1/decisions",
        params={"task": "Refactor a big repo with an agent", "max_monthly_usd": cap},
    ).json()
    assert response["interpreted_from_task"] == ["coding", "agentic"]
    assert "left out" in " ".join(response["explanation"])


def test_price_cliffs_warn_where_the_price_jumps() -> None:
    price = {
        "currency": "USD",
        "tiers": [
            {
                "name": "standard",
                "conditions": {"max_input_tokens": 200_000},
                "input": 2.0,
                "cached": 0.2,
                "output": 10.0,
            },
            {
                "name": "long",
                "conditions": {"min_input_tokens": 200_001},
                "input": 4.0,
                "cached": 0.4,
                "output": 15.0,
            },
        ],
    }
    assert engine.price_cliffs(price, 10_000, "2026-12-25") == []
    near = engine.price_cliffs(price, 180_000, "2026-12-25")
    # The tier starts at 200,001 tokens; the warning names the round number it lies above.
    assert near == [
        {"kind": "size", "state": "near", "at": 200_000, "input_factor": 2.0, "output_factor": 1.5}
    ]
    assert engine.price_cliffs(price, 300_000, "2026-12-25")[0]["state"] == "above"
    assert engine.price_cliffs(price, 200_000, "2026-12-25")[0]["state"] == "near"
    assert engine.price_cliffs(price, 200_001, "2026-12-25")[0]["state"] == "above"

    dated = {
        "currency": "USD",
        "tiers": [
            {
                "name": "now",
                "conditions": {"effective_until": "2026-12-31"},
                "input": 1.0,
                "output": 4.0,
            },
            {
                "name": "later",
                "conditions": {"effective_from": "2027-01-01"},
                "input": 2.0,
                "output": 8.0,
            },
        ],
    }
    assert engine.price_cliffs(dated, 1000, "2026-12-25") == [
        {"kind": "date", "from": "2027-01-01", "days": 7, "input_factor": 2.0, "output_factor": 2.0}
    ]
    # Once the new price is in force, or when it is far away, there is nothing to warn about.
    assert engine.price_cliffs(dated, 1000, "2027-02-01") == []
    assert engine.price_cliffs(dated, 1000, "2026-06-01") == []

    peak = {
        "currency": "USD",
        "tiers": [
            {"name": "off_peak", "conditions": {"window": "nights"}, "input": 1.0, "output": 2.0},
            {
                "name": "peak",
                "conditions": {"window": "weekday mornings"},
                "input": 2.0,
                "output": 4.0,
            },
        ],
    }
    assert [item["kind"] for item in engine.price_cliffs(peak, 1000, "2026-12-25")] == ["peak"]
    flat = {"currency": "USD", "tiers": [{"name": "standard", "input": 1.0, "output": 2.0}]}
    assert engine.price_cliffs(flat, 10**9, "2026-12-25") == []


def test_check_explains_what_migration_costs(catalog: dict[str, Any], client: TestClient) -> None:
    models, today = catalog["models"], catalog["today"]
    checked = engine.check(models, "gpt-4o", today)
    move = checked["migration"]
    target = engine.resolve(models, move["to"]["slug"])
    source = engine.resolve(models, move["from"]["slug"])
    assert move["official"] and move["to"]["id"] == checked["replacement"]["id"]
    assert move["context"] == {"from": source["context"], "to": target["context"]}
    assert set(move["inputs_lost"]) == set(source["inputs"] or []) - set(target["inputs"] or [])
    assert set(move["features_gained"]) == set(target["features"]) - set(source["features"])
    if move["price"]:
        assert move["price"]["input_factor"] == pytest.approx(
            move["price"]["to"]["input"] / move["price"]["from"]["input"], abs=0.01
        )
    # A current model needs no migration; an unknown id has none.
    assert engine.check(models, "gpt-6.2-sol", today)["migration"] is None
    assert "migration" not in engine.check(models, "zzz", today)

    # Costs carry readable warnings when the workload crosses a price step.
    big = client.get(
        "/v1/costs",
        params={"input_tokens": 400_000, "output_tokens": 1000, "requests": 10, "lang": "zh"},
    ).json()["data"]
    warned = [row for row in big if row["cost"]["warnings"]]
    assert warned and all("倍" in row["cost"]["warnings"][0] for row in warned)


def test_task_keywords_match_words_not_fragments() -> None:
    def read(text: str) -> set[str]:
        return set(interpret_task(text))

    # "repo" is not in "report", "voice" is not in "invoices", "local" is not "localization".
    assert "coding" not in read("write the quarterly report")
    assert "multimodal" not in read("extract fields from scanned invoices")
    assert "self_hosting" not in read("localization of our app")
    # Stems and endings still work.
    assert {"knowledge_work", "long_context"} <= read("summarize long PDFs")
    assert {"high_volume", "cost_efficiency"} <= read("classify millions of tickets cheaply")
    assert "coding" in read("debugging two repos") and "coding" in read("a REST API in Python")
    assert "web_research" in read("research the web for sources")
    # Chinese keywords match anywhere in the sentence.
    assert {"coding", "long_context"} <= read("重构一个大型代码库")


def chain_of(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [result["primary"], *result["fallbacks"]]


def test_every_step_of_a_route_says_where_the_rule_put_it_and_what_moved_it(
    catalog: dict[str, Any],
) -> None:
    models, today = catalog["models"], catalog["today"]
    plain = engine.route(models, ROUTE_POOL, ["coding"], today, "quality", {}, None, False)
    spread = engine.route(models, ROUTE_POOL, ["coding"], today, "quality", {}, None, True)

    # Without spreading, the chain is the rule's own order and says so.
    assert [step["rank"] for step in chain_of(plain)] == list(range(1, len(ROUTE_POOL) + 1))
    codes = [step["why"][-1]["code"] for step in chain_of(plain)]
    assert codes[0] == "rule_first" and set(codes[1:]) == {"rule_order"}

    # Spreading keeps the same models and ranks, in another order.
    steps = chain_of(spread)
    assert sorted(step["rank"] for step in steps) == sorted(
        step["rank"] for step in chain_of(plain)
    )
    by_id = {step["query"]: step for step in steps}
    for position, step in enumerate(steps, start=1):
        reason = step["why"][-1]
        assert reason["rank"] == step["rank"]
        if step["rank"] > position:
            # Moved forward: over models the rule ranks higher, which now come later.
            assert reason["code"] == "moved_up" and reason["for"] == "provider" and reason["past"]
            assert all(by_id[name]["rank"] < step["rank"] for name in reason["past"])
            assert step["provider"] != steps[position - 2]["provider"]
        elif step["rank"] < position:
            assert reason["code"] == "moved_back"
        else:
            assert reason["code"] in ("rule_first", "rule_order")
    assert any(step["why"][-1]["code"] == "moved_up" for step in steps)


def test_a_route_gives_the_order_under_every_priority(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    for priority in engine.PRIORITIES:
        result = engine.route(models, [*ROUTE_POOL, "gpt-4.1", "nope"], ["coding"], today, priority)
        assert set(result["orders"]) == set(engine.PRIORITIES)
        assert result["orders"][priority] == [step["query"] for step in chain_of(result)]
        # Each order holds the same usable models; a model on its way out stays last.
        assert all(
            sorted(order) == sorted(result["orders"][priority])
            for order in result["orders"].values()
        )
        assert all(order[-1] == "gpt-4.1" for order in result["orders"].values())
    assert engine.route(models, ["nope"], [], today)["orders"] == {}


def test_models_behind_one_endpoint_are_not_a_fallback_for_that_endpoint(
    catalog: dict[str, Any],
) -> None:
    models, today = catalog["models"], catalog["today"]
    one = engine.route(
        models, ROUTE_POOL, ["coding"], today, endpoints={name: "gateway" for name in ROUTE_POOL}
    )
    assert {"code": "single_endpoint", "endpoint": "gateway"} in one["warnings"]
    assert all("same_endpoint" in step["flags"] for step in one["fallbacks"])
    # Behind one gateway the steps still change provider: an upstream outage is still covered.
    untold = engine.route(models, ROUTE_POOL, ["coding"], today)
    assert [step["query"] for step in chain_of(one)] == [step["query"] for step in chain_of(untold)]
    assert not [item for item in untold["warnings"] if item["code"] == "single_endpoint"]
    assert all(step["endpoint"] is None for step in chain_of(untold))

    # With two endpoints, the first fallback leaves the primary's endpoint.
    two = engine.route(
        models,
        ROUTE_POOL,
        ["coding"],
        today,
        "quality",
        endpoints={name: ("a" if place < 4 else "b") for place, name in enumerate(ROUTE_POOL)},
    )
    assert two["primary"]["endpoint"] != two["fallbacks"][0]["endpoint"]
    assert not [item for item in two["warnings"] if item["code"] == "single_endpoint"]
    moved = [step for step in two["fallbacks"] if step["why"][-1]["code"] == "moved_up"]
    assert moved and moved[0]["why"][-1]["for"] == "endpoint"


def test_a_model_that_did_not_answer_is_left_out_of_the_route(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    seen = {
        "GPT-6.2-SOL": {"ok": False, "error": "HTTP 401"},
        "gemini-4-neon": {"ok": True, "first_token_ms": 420},
    }
    result = engine.route(models, ROUTE_POOL, ["coding"], today, observed=seen)
    out = [item for item in result["excluded"] if item["reason"] == "unreachable"]
    assert [item["query"] for item in out] == ["gpt-6.2-sol"] and out[0]["detail"] == "HTTP 401"
    steps = {step["query"]: step for step in chain_of(result)}
    assert "gpt-6.2-sol" not in steps
    assert steps["gemini-4-neon"]["observed"] == {"ok": True, "first_token_ms": 420}
    assert steps["claude-fable-5-2"]["observed"] is None


def test_every_route_code_has_a_sentence_in_both_languages(catalog: dict[str, Any]) -> None:
    texts = catalog["texts"]["route"]
    assert {"rule_first", "rule_order", "moved_up", "moved_back", "less_coverage"} <= set(
        texts["why"]
    )
    assert {"endpoint", "provider"} <= set(texts["spread"])
    assert "single_endpoint" in texts["warnings"] and "same_endpoint" in texts["flags"]
    assert "unreachable" in texts["excluded"]
    for table in ("why", "spread", "warnings", "flags", "excluded"):
        assert all(item["en"] and item["zh"] for item in texts[table].values()), table


def test_a_review_reports_only_the_callers_models(catalog: dict[str, Any]) -> None:
    models, today = catalog["models"], catalog["today"]
    result = engine.review(models, REVIEW_IDS, today, REVIEW_EVENTS, "2026-12-01")
    items = {item["query"]: item for item in result["items"]}
    # One entry per model: the second spelling of the same model is not repeated.
    assert "GPT-6.2 Sol" not in items and len(items) == len(REVIEW_IDS) - 1

    def codes(query: str) -> list[str]:
        return [finding["code"] for finding in items[query]["findings"]]

    assert codes("not-a-model") == ["unknown"] and not items["not-a-model"]["found"]
    leaving = items["gpt-4.1"]["findings"]
    assert leaving[0]["code"] == "deprecated" and leaving[0]["tone"] == "warn"
    assert leaving[0]["days_left"] == items["gpt-4.1"]["days_left"] and leaving[0]["replacement"]
    assert {"code": "changed", "type": "retirement_set"}.items() <= leaving[1].items()
    assert leaving[1]["tone"] == "warn"

    # Events before `since`, on other models, and the model's own arrival are left out.
    changed = [
        finding for finding in items["gpt-6.2-sol"]["findings"] if finding["code"] == "changed"
    ]
    assert [finding["date"] for finding in changed] == ["2026-12-20"]
    assert changed[0]["tone"] == "info" and changed[0]["summary"]["zh"]
    everything = engine.review(models, REVIEW_IDS, today, REVIEW_EVENTS)
    sol = next(item for item in everything["items"] if item["query"] == "gpt-6.2-sol")
    dates = [finding["date"] for finding in sol["findings"] if finding["code"] == "changed"]
    assert dates == ["2026-12-20", "2026-11-02"] and everything["since"] is None

    # New models: only from providers in use, and not the ones already on the list.
    assert [entry["model"]["slug"] for entry in result["new_models"]] == ["openai-gpt-6-3-astra"]
    assert result["attention"] and result["summary"]["unknown"] == 1
    assert result["summary"]["need_attention"] == sum(
        1 for item in result["items"] if any(f["tone"] == "warn" for f in item["findings"])
    )
    quiet = engine.review(models, ["gpt-6.2-sol"], today)
    assert not quiet["attention"] and quiet["new_models"] == []


def test_a_review_names_a_better_option_only_when_the_numbers_say_so(
    catalog: dict[str, Any],
) -> None:
    models, today = catalog["models"], catalog["today"]
    by_slug = {model["slug"]: model for model in models}
    in_service = [model["id"] for model in models if model["status"] in engine.SUGGESTABLE]
    result = engine.review(models, in_service, today)
    seen = set()
    for item in result["items"]:
        own = by_slug[item["model"]["slug"]]
        bill = engine.estimate_cost(own, engine.REFERENCE_WORKLOAD, today)
        for finding in item["findings"]:
            if finding["code"] not in ("successor", "cheaper_peer"):
                continue
            seen.add(finding["code"])
            other = by_slug[finding["model"]["slug"]]
            cost = engine.estimate_cost(other, engine.REFERENCE_WORKLOAD, today)["monthly_usd"]
            assert other["status"] in engine.SUGGESTABLE and finding["tone"] == "info"
            assert set(own["inputs"]) <= set(other["inputs"])
            assert finding["index"] == {"from": own["index"], "to": other["index"]}
            if finding["code"] == "successor":
                assert other["provider"] == own["provider"] and other["released"] > own["released"]
                assert other["index"] > own["index"]
                assert cost <= bill["monthly_usd"] * engine.SUCCESSOR_PRICE
            else:
                assert other["index"] >= own["index"]
                assert cost <= bill["monthly_usd"] * engine.CHEAPER_SHARE
                assert finding["saving_percent"] >= 20
        # A model without an index or a price is never compared.
        if own["index"] is None or bill is None:
            assert not {f["code"] for f in item["findings"]} & {"successor", "cheaper_peer"}
    assert seen == {"successor", "cheaper_peer"}
