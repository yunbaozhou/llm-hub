import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from llm_hub.catalog import exporters

STEPS = [
    {"id": "claude-sonnet-x", "provider": "anthropic", "query": "claude-sonnet-x"},
    {"id": "gpt-x", "provider": "openai", "query": "openai/gpt-x"},
    {"id": "gemini-x", "provider": "google", "query": "gemini-x"},
    {"id": "kimi-x", "provider": "moonshot-ai", "query": "kimi-x"},
]
TEAM = {
    "planner": STEPS[:2],
    "coder": [STEPS[1], STEPS[0], STEPS[2]],
    "extractor": [STEPS[2]],
    "idle": [],
}
CASES: list[dict[str, Any]] = [
    *[{"kind": "route", "steps": STEPS, "target": target} for target in exporters.TARGETS],
    *[{"kind": "route", "steps": STEPS[:1], "target": target} for target in exporters.TARGETS],
    {"kind": "team", "routes": TEAM, "target": "litellm"},
]


def run(case: dict[str, Any]) -> dict[str, Any]:
    if case["kind"] == "team":
        return exporters.export_team(case["routes"], case["target"])
    return exporters.export_route(case["steps"], case["target"])


def test_litellm_config_is_valid_yaml_with_the_chain_in_order() -> None:
    result = exporters.export_route(STEPS, "litellm")
    config = yaml.safe_load(result["content"])
    names = [item["model_name"] for item in config["model_list"]]
    assert names == [step["id"] for step in STEPS]
    assert config["router_settings"]["fallbacks"] == [{names[0]: names[1:]}]
    models = [item["litellm_params"]["model"] for item in config["model_list"]]
    assert models[:3] == ["anthropic/claude-sonnet-x", "openai/gpt-x", "gemini/gemini-x"]
    assert config["model_list"][0]["litellm_params"]["api_key"] == "os.environ/ANTHROPIC_API_KEY"
    # A provider whose prefix is not known is flagged rather than passed off as known.
    assert "moonshot-ai/kimi-x" in result["notes"][-1]["en"]
    assert "anthropic/claude-sonnet-x" not in result["notes"][-1]["en"]


def test_team_export_gives_every_role_its_own_alias_and_chain() -> None:
    config = yaml.safe_load(exporters.export_team(TEAM)["content"])
    names = [item["model_name"] for item in config["model_list"]]
    assert names == [
        "planner",
        "planner-fallback-1",
        "coder",
        "coder-fallback-1",
        "coder-fallback-2",
        "extractor",
    ]
    assert config["router_settings"]["fallbacks"] == [
        {"planner": ["planner-fallback-1"]},
        {"coder": ["coder-fallback-1", "coder-fallback-2"]},
    ]
    with pytest.raises(ValueError):
        exporters.export_team(TEAM, "openrouter")
    with pytest.raises(ValueError):
        exporters.export_team({"idle": []})


def test_each_target_keeps_the_primary_first() -> None:
    openrouter = json.loads(exporters.export_route(STEPS, "openrouter")["content"])
    # The caller's own slash-form id is kept; conventional ones are flagged.
    assert openrouter["models"][:2] == ["anthropic/claude-sonnet-x", "openai/gpt-x"]
    flagged = exporters.export_route(STEPS, "openrouter")["notes"][-1]["en"]
    assert "anthropic/claude-sonnet-x" in flagged and "openai/gpt-x" not in flagged

    portkey = json.loads(exporters.export_route(STEPS, "portkey")["content"])
    assert portkey["strategy"] == {"mode": "fallback"}
    assert portkey["targets"][0] == {"override_params": {"model": "@anthropic/claude-sonnet-x"}}

    vercel = exporters.export_route(STEPS, "vercel")["content"]
    assert "model: 'anthropic/claude-sonnet-x'" in vercel
    assert "models: ['openai/gpt-x', 'google/gemini-x', 'moonshot-ai/kimi-x']" in vercel

    langchain = exporters.export_route(STEPS, "langchain")["content"]
    assert langchain.index('init_chat_model("anthropic:claude-sonnet-x")') < langchain.index(
        "with_fallbacks"
    )
    compile(langchain, "langchain", "exec")
    compile(exporters.export_route(STEPS, "pydantic-ai")["content"], "pydantic", "exec")

    for target, meta in exporters.TARGETS.items():
        result = exporters.export_route(STEPS[:1], target)
        assert result["doc"] == meta["doc"] and result["content"].endswith("\n")
    with pytest.raises(ValueError):
        exporters.export_route(STEPS, "nonsense")
    with pytest.raises(ValueError):
        exporters.export_route([], "litellm")


def test_browser_exporters_match_python(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps(CASES), encoding="utf-8")
    script = Path(__file__).with_name("exporters_parity.js")
    done = subprocess.run(
        [node, str(script), str(cases)], capture_output=True, text=True, check=True
    )
    for case, theirs in zip(CASES, json.loads(done.stdout), strict=True):
        assert run(case) == theirs, case["target"]


def test_routes_and_teams_can_be_exported_over_the_api(client: TestClient) -> None:
    route = client.get(
        "/v1/routes",
        params={
            "models": "claude-sonnet-5-6,gpt-6.2-sol",
            "strength": "coding",
            "export": "litellm",
        },
    ).json()
    config = yaml.safe_load(route["export"]["content"])
    chain = [route["primary"]["id"], *[item["id"] for item in route["fallbacks"]]]
    assert [item["model_name"] for item in config["model_list"]] == chain
    assert route["export"]["doc"].startswith("https://")
    assert (
        client.get("/v1/routes", params={"models": "gpt-6.2-sol", "export": "nope"}).status_code
        == 422
    )

    team = client.get("/v1/teams", params={"roles": "planner,coder", "export": "litellm"}).json()
    names = [item["model_name"] for item in yaml.safe_load(team["export"]["content"])["model_list"]]
    assert "planner" in names and "coder" in names
