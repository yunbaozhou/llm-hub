import json

from fastapi.testclient import TestClient

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def rpc(client: TestClient, method: str, params: dict | None = None, path: str = "/mcp") -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    response = client.post(path, headers=HEADERS, json=body)
    assert response.status_code == 200, response.text
    return response.json()["result"]


def call(client: TestClient, name: str, arguments: dict) -> dict:
    result = rpc(client, "tools/call", {"name": name, "arguments": arguments})
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def test_mcp_initializes_without_a_redirect_and_lists_read_only_tools(client: TestClient) -> None:
    info = rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "0"},
        },
    )
    assert info["serverInfo"]["name"] == "LLM Hub"
    assert "provider_declared" in info["instructions"]

    tools = rpc(client, "tools/list")["tools"]
    assert {tool["name"] for tool in tools} == {
        "list_strengths",
        "review_models",
        "recommend_models",
        "get_model",
        "compare_models",
        "search_models",
        "list_changes",
        "decide_model",
        "estimate_cost",
        "plan_agent_team",
        "check_model",
        "list_lifecycle",
        "route_models",
    }
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    assert rpc(client, "tools/list", path="/mcp/")["tools"]


def test_mcp_tools_return_the_same_data_as_the_api(client: TestClient) -> None:
    recommended = call(client, "recommend_models", {"strengths": ["overall_intelligence"]})
    api = client.get("/v1/recommendations", params={"strength": "overall_intelligence"}).json()
    assert [item["slug"] for item in recommended["data"]] == [item["slug"] for item in api["data"]]

    profile = call(client, "get_model", {"model": "claude-opus-5-6", "lang": "zh"})
    assert profile["name"] == "Claude Opus 5.6"
    assert any(item["label"] == "代码工程" for item in profile["strengths"])

    comparison = call(client, "compare_models", {"models": ["gpt-6.2-sol", "grok-4.7"]})
    assert len(comparison["models"]) == 2 and comparison["strength_matrix"]

    found = call(client, "search_models", {"query": "kimi"})
    assert any(item["api_model_id"] == "kimi-k3" for item in found["data"])
    assert call(client, "list_changes", {"limit": 3})["data"]


def test_mcp_tools_explain_bad_input(client: TestClient) -> None:
    assert "error" in call(client, "get_model", {"model": "no-such-model"})
    assert "error" in call(client, "recommend_models", {"strengths": ["magic"]})
    assert "error" in call(client, "compare_models", {"models": ["only-one"]})

    resources = rpc(client, "resources/list")["resources"]
    assert any(item["uri"] == "llmhub://strengths" for item in resources)
    prompts = rpc(client, "prompts/list")["prompts"]
    assert [item["name"] for item in prompts] == ["choose_model"]
