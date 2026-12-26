"""The pages ask the service for answers; the catalog is not sent to the browser."""

import re
import time
from typing import Any

from fastapi.testclient import TestClient

from llm_hub.catalog import engine
from llm_hub.config import get_settings
from llm_hub.web_queries import SHOWN_CANDIDATES, page_token, valid_page_token

TOKEN = re.compile(r'data-token="([^"]+)"')


def token_of(client: TestClient, page: str = "/") -> str:
    html = client.get(page, headers={"Accept": "text/html"}).text
    found = TOKEN.search(html)
    assert found, "the page carries no query token"
    return found.group(1)


def ask(client: TestClient, kind: str, params: dict[str, Any], **headers: str) -> Any:
    sent = {"X-Page-Token": token_of(client), **headers}
    return client.post("/web/query", json={"kind": kind, "params": params}, headers=sent)


def whole_records(value: Any) -> int:
    """How many complete model records a response holds, at any depth."""
    if isinstance(value, dict):
        own = 1 if "strengths" in value and "call" in value else 0
        return own + sum(whole_records(item) for item in value.values())
    if isinstance(value, list):
        return sum(whole_records(item) for item in value)
    return 0


def catalog(client: TestClient) -> dict[str, Any]:
    return client.get("/v1/catalog").json()


def test_a_page_carries_a_token_and_no_address_of_the_catalog(client: TestClient) -> None:
    for page in ("/", "/cost", "/team", "/route", "/lifecycle", "/compare", "/en/"):
        html = client.get(page, headers={"Accept": "text/html"}).text
        assert valid_page_token(TOKEN.search(html).group(1)), page
        # Nothing tells the page scripts where a whole catalog could be downloaded.
        assert "data-catalog" not in html and "data-static" not in html, page


def test_the_vocabulary_comes_without_models(client: TestClient) -> None:
    response = client.get("/web/meta", headers={"X-Page-Token": token_of(client)})
    assert response.status_code == 200
    document = response.json()
    assert "models" not in document and whole_records(document) == 0
    assert {"dimensions", "texts", "priorities", "roles", "task_keywords"} <= set(document)
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Robots-Tag"] == "noindex"


def test_a_decision_matches_the_engine_and_carries_only_the_models_it_shows(
    client: TestClient,
) -> None:
    document = catalog(client)
    params = {
        "wanted": ["coding", "agentic"],
        "priority": "quality",
        "constraints": {"min_context": 100000, "inputs": [], "open_weights": None},
        "workload": None,
    }
    body = ask(client, "decide", params).json()
    expected = engine.decide(
        document["models"],
        ["coding", "agentic"],
        document["today"],
        "quality",
        {"min_context": 100000, "open_weights": None, "inputs": [], "max_monthly_usd": None},
        None,
    )
    result = body["result"]
    assert result["pick"] == expected["pick"]
    assert result["reasons"] == expected["reasons"]
    assert result["fallbacks"] == expected["fallbacks"]
    assert result["considered"] == expected["considered"]
    assert result["ranking"] == expected["ranking"][:SHOWN_CANDIDATES]
    # The records sent along are the candidates on screen, and nothing else.
    assert set(body["models"]) == {entry["slug"] for entry in result["ranking"]}
    assert whole_records(result) == 0 and len(body["models"]) <= SHOWN_CANDIDATES
    assert len(body["models"]) < len(document["models"]) / 4
    pick = body["models"][result["pick"]["slug"]]
    assert pick["index_total"] >= pick["index_place"] >= 0


def test_the_other_page_queries_match_the_engine(client: TestClient) -> None:
    document = catalog(client)
    models, today = document["models"], document["today"]
    workload = {"input_tokens": 3000, "output_tokens": 1000, "requests": 1000, "cached_fraction": 0}

    rows = ask(client, "cost", {"workload": workload, "wanted": []}).json()["result"]
    expected = engine.cost_table(models, workload, today, [])
    assert [row["model"]["slug"] for row in rows] == [row["model"]["slug"] for row in expected]
    assert [row["cost"] for row in rows] == [row["cost"] for row in expected]
    assert set(rows[0]["model"]) == {"id", "slug", "name", "provider", "provider_name", "price"}

    mine = [models[0]["id"], models[1]["id"], "not-a-model"]
    team = ask(client, "team", {"roles": ["planner", "coder"], "pool": mine}).json()["result"]
    assert [item["role"] for item in team["plan"]] == ["planner", "coder"]
    assert team["missing"] == ["not-a-model"] and team["only_count"] == 2
    assert all(item["decision"]["ranking"] == [] for item in team["plan"])

    route = ask(client, "route", {"ids": mine, "wanted": ["coding"], "priority": "balanced"})
    expected_route = engine.route(models, mine, ["coding"], today, "balanced", {"inputs": []})
    assert route.json()["result"]["primary"] == expected_route["primary"]
    assert route.json()["result"]["excluded"] == expected_route["excluded"]

    leaving = next(model for model in models if model["status"] == "deprecated")
    check = ask(client, "check", {"query": leaving["id"]}).json()["result"]
    expected_check = engine.check(models, leaving["id"], today)
    assert check["verdict"] == expected_check["verdict"] == "deprecated"
    assert check["migration"] == expected_check["migration"]

    pair = [models[0]["slug"], models[1]["slug"]]
    compared = ask(client, "compare", {"slugs": pair}).json()
    assert compared["result"]["slugs"] == pair and set(compared["models"]) == set(pair)
    assert set(compared["result"]["options"][0]) == {"slug", "name", "provider_name"}

    for kind, params in (
        ("cost", {"workload": workload}),
        ("team", {"roles": ["planner"]}),
        ("route", {"ids": mine}),
        ("check", {"query": leaving["id"]}),
    ):
        assert whole_records(ask(client, kind, params).json()) == 0, kind


def test_page_queries_answer_only_a_page_of_this_site(client: TestClient) -> None:
    query = {"kind": "check", "params": {"query": "gpt-4.1"}}
    assert client.post("/web/query", json=query).status_code == 403
    assert client.get("/web/meta").status_code == 403
    forged = {"X-Page-Token": f"{int(time.time())}.{'0' * 32}"}
    assert client.post("/web/query", json=query, headers=forged).status_code == 403
    hours = get_settings().page_token_hours
    stale = {"X-Page-Token": page_token(time.time() - hours * 3600 - 120)}
    assert client.post("/web/query", json=query, headers=stale).status_code == 403
    assert (
        ask(client, "check", query["params"], **{"Sec-Fetch-Site": "cross-site"}).status_code == 403
    )
    assert (
        ask(client, "check", query["params"], Origin="https://elsewhere.example").status_code == 403
    )
    same = ask(client, "check", query["params"], **{"Sec-Fetch-Site": "same-origin"})
    assert same.status_code == 200 and same.json()["result"]["found"]
    assert ask(client, "everything", {}).status_code == 422


def test_page_queries_are_limited_per_visitor(client: TestClient) -> None:
    settings = get_settings()
    before = settings.web_rate_limit_per_minute
    settings.web_rate_limit_per_minute = 1
    try:
        answers = [ask(client, "check", {"query": "gpt-4.1"}).status_code for _ in range(2)]
    finally:
        settings.web_rate_limit_per_minute = before
    assert 429 in answers


def test_page_queries_work_when_the_api_needs_a_key(client: TestClient) -> None:
    settings = get_settings()
    settings.require_api_key = True
    try:
        assert client.get("/v1/check?model=gpt-4.1").status_code == 401
        answer = ask(client, "check", {"query": "gpt-4.1"})
        assert answer.status_code == 200 and answer.json()["result"]["found"]
    finally:
        settings.require_api_key = None
