import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from llm_hub.catalog import briefs, engine
from llm_hub.catalog.intel import DIMENSION_LABELS, TEXTS


def model(slug: str, **changes: Any) -> dict[str, Any]:
    base = {
        "id": slug,
        "slug": slug,
        "name": slug.title(),
        "provider": "acme",
        "provider_name": "Acme",
        "status": "active",
        "context": 200_000,
        "max_output": 32_000,
        "inputs": ["text", "image"],
        "features": ["tool_calling", "batch"],
        "strengths": [
            {"dimension": "coding", "basis": "benchmark"},
            {"dimension": "vision", "basis": "provider_declared"},
        ],
        "index": 140.0,
        "price": {
            "currency": "USD",
            "tiers": [{"name": "standard", "conditions": {}, "input": 2, "output": 8}],
        },
    }
    return {**base, **changes}


def price(currency: str, input_price: float, output_price: float) -> dict[str, Any]:
    tier = {"name": "standard", "conditions": {}, "input": input_price, "output": output_price}
    return {"currency": currency, "tiers": [tier]}


OLD = model("old")
MIGRATIONS = {
    "dearer and narrower": model(
        "new",
        context=128_000,
        max_output=16_000,
        inputs=["text"],
        features=["tool_calling"],
        strengths=[{"dimension": "reasoning", "basis": "benchmark"}],
        index=151.5,
        price=price("USD", 4, 12),
    ),
    "cheaper and wider": model(
        "new",
        context=1_000_000,
        max_output=64_000,
        inputs=["text", "image", "audio"],
        features=["tool_calling", "batch", "structured_output"],
        index=133,
        price=price("USD", 0.5, 2),
    ),
    "same price": model("new"),
    "no price": model("new", price=None),
    "aging target": model("new", status="legacy"),
    "another currency": model("new", price=price("CNY", 4, 16)),
}
CLIFFS = [
    {"kind": "size", "state": "above", "at": 272_000, "input_factor": 2.0, "output_factor": 1.5},
    {"kind": "size", "state": "near", "at": 200_000, "input_factor": 2, "output_factor": 1.33},
    {"kind": "date", "from": "2027-02-01", "days": 38, "input_factor": 1.25, "output_factor": 1.0},
    {"kind": "peak", "window": "09:00-18:00 UTC+8", "input_factor": 2, "output_factor": 2},
]


def cases() -> list[dict[str, Any]]:
    found = []
    for lang in ("en", "zh"):
        found.append({"kind": "cliffs", "cliffs": CLIFFS, "lang": lang})
        for target in MIGRATIONS.values():
            for basis in ("official", "same_provider", "catalog"):
                brief = engine.migration(OLD, target, "2026-12-25", basis)
                found.append({"kind": "migration", "migration": brief, "lang": lang})
        found.append({"kind": "migration", "migration": None, "lang": lang})
    return found


def run(case: dict[str, Any]) -> Any:
    if case["kind"] == "cliffs":
        return briefs.cliff_messages(case["cliffs"], TEXTS, case["lang"])
    return briefs.migration_lines(case["migration"], TEXTS, DIMENSION_LABELS, case["lang"])


def lines(name: str, lang: str = "en", basis: str = "official") -> dict[str, dict[str, str]]:
    brief = engine.migration(OLD, MIGRATIONS[name], "2026-12-25", basis)
    found = briefs.migration_lines(brief, TEXTS, DIMENSION_LABELS, lang)
    return {line["code"]: line for line in found}


def test_a_dearer_narrower_replacement_is_spelled_out_as_warnings() -> None:
    found = lines("dearer and narrower")
    assert found["price"]["tone"] == "warn"
    assert (
        "$2 to $4 (x2)" in found["price"]["text"] and "$8 to $12 (x1.5)" in found["price"]["text"]
    )
    assert found["cost"]["tone"] == "warn"
    assert "200,000 to 128,000" in found["context_smaller"]["text"]
    assert "32,000 to 16,000" in found["output_smaller"]["text"]
    assert found["inputs_lost"]["text"] == "No longer accepted as input: image."
    assert found["strengths_lost"]["text"].endswith(
        "on: software engineering, visual understanding."
    )
    assert "batch" in found["features_lost"]["text"]
    assert {found[code]["tone"] for code in ("inputs_lost", "features_lost", "strengths_lost")} == {
        "warn"
    }
    assert found["index"]["tone"] == "good" and "140 to 151.5" in found["index"]["text"]


def test_a_cheaper_wider_replacement_reads_as_good_news() -> None:
    found = lines("cheaper and wider", lang="zh")
    assert found["price"]["tone"] == "good" and "0.25 倍" in found["price"]["text"]
    assert found["cost"]["tone"] == "good"
    assert "1,000,000" in found["context_larger"]["text"]
    assert "音频" in found["inputs_gained"]["text"]
    assert "结构化输出" in found["features_gained"]["text"]
    assert not {"inputs_lost", "features_lost", "context_smaller"} & set(found)
    assert found["index"]["tone"] == "warn"


def test_the_brief_says_who_chose_the_target_and_what_it_cannot_tell() -> None:
    official = lines("same price")
    assert "target_official" in official
    assert "target_same_provider" in lines("same price", basis="same_provider")
    assert "target_catalog" in lines("same price", basis="catalog")
    assert "price_same" in official and "cost" not in official
    assert list(official)[-1] == "not_covered"
    assert "price_unknown" in lines("no price")


def test_prices_in_another_currency_keep_their_symbol_and_compare_in_dollars() -> None:
    found = lines("another currency")
    assert "$2 to ¥4" in found["price"]["text"]
    assert "(x2)" not in found["price"]["text"]


def test_amounts_print_the_same_way_everywhere() -> None:
    assert briefs.money(1234.5) == "$1,234.50"
    assert briefs.money(0.005) == "$0.01"
    assert briefs.money(12, "CNY") == "¥12.00"
    assert briefs.number(2.0) == "2" and briefs.number(1.33) == "1.33"
    assert briefs.number(272_000) == "272,000" and briefs.number(8192) == "8192"


def test_every_migration_sentence_fills_its_placeholders() -> None:
    for case in cases():
        for line in run(case) if case["kind"] == "migration" else []:
            assert "{" not in line["text"], line
        if case["kind"] == "cliffs":
            assert all("{" not in text for text in run(case))


def test_browser_wording_matches_python(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    shared = tmp_path / "cases.json"
    payload = {"texts": TEXTS, "dimensions": DIMENSION_LABELS, "cases": cases()}
    shared.write_text(json.dumps(payload), encoding="utf-8")
    script = Path(__file__).with_name("briefs_parity.js")
    done = subprocess.run(
        [node, str(script), str(shared)], capture_output=True, text=True, check=True
    )
    for case, theirs in zip(cases(), json.loads(done.stdout), strict=True):
        assert run(case) == theirs


def test_check_endpoint_returns_a_migration_brief(client: TestClient) -> None:
    calendar = client.get("/v1/lifecycle").json()["data"]
    leaving = next(row for row in calendar if row["status"] in {"deprecated", "retired"})
    result = client.get("/v1/check", params={"model": leaving["model"]["id"], "lang": "zh"}).json()
    brief = result["migration"]["brief"]
    assert brief[0]["code"] == f"target_{result['migration']['basis']}"
    assert brief[-1]["code"] == "not_covered"
    assert all(line["tone"] in {"info", "warn", "good"} and line["text"] for line in brief)
    catalog = client.get("/v1/catalog").json()
    assert {"migration", "inputs", "features", "cliffs"} <= set(catalog["texts"])


def test_check_says_how_the_string_matched_and_where_the_provider_explains(
    client: TestClient,
) -> None:
    exact = client.get("/v1/check", params={"model": "gpt-4.1"}).json()
    assert exact["matched_by"] == "id" and "match_note" not in exact
    assert exact["notice"]["url"].startswith("https://developers.openai.com/")
    by_name = client.get("/v1/check", params={"model": "GPT 4.1", "lang": "zh"}).json()
    assert by_name["matched_by"] == "name" and "`gpt-4.1`" in by_name["match_note"]
    alias = client.get("/v1/check", params={"model": "mistral-large"}).json()
    assert alias["matched_by"] == "alias"
    assert "is an alias" in alias["match_note"] and "{" not in alias["match_note"]
    # A current model needs no pointer to deprecation notices.
    assert "notice" not in client.get("/v1/check", params={"model": "gpt-6.2-sol"}).json()
    catalog = client.get("/v1/catalog").json()
    assert set(catalog["texts"]["matched"]) == {"alias", "name"}
    assert all(item["url"].startswith("https://") for item in catalog["lifecycle_sources"].values())


def test_a_replacement_that_is_itself_leaving_is_called_out() -> None:
    found = lines("aging target", lang="zh")
    assert list(found)[:2] == ["target_official", "target_aging"]
    assert found["target_aging"]["tone"] == "warn" and "旧版" in found["target_aging"]["text"]
    assert "target_aging" not in lines("same price")


def test_route_and_review_wording_matches_in_the_browser(
    client: TestClient, tmp_path: Path
) -> None:
    """Every sentence about a route or a review reads the same from Python and the browser."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    catalog = client.get("/v1/catalog").json()
    models, today = catalog["models"], catalog["today"]
    in_service = [model["id"] for model in models if model["status"] in engine.SUGGESTABLE]
    leaving = [model["id"] for model in models if model["status"] in ("deprecated", "retired")]
    pool = [*in_service[:14], *leaving[:3], "not-a-model"]
    changes = [
        {
            "id": f"e{place}",
            "date": "2026-12-20",
            "type": kind,
            "model": {"slug": model["slug"]},
            "summary": {"en": f"{kind} en", "zh": f"{kind} 中文"},
        }
        for place, (kind, model) in enumerate(
            zip(("price_changed", "model_added", "retirement_set"), models, strict=False)
        )
    ]
    routes = [
        engine.route(models, pool, ["coding"], today, "balanced", {"min_context": 300000}),
        engine.route(
            models,
            pool,
            ["coding", "vision"],
            today,
            "quality",
            endpoints={name: "gateway" for name in pool},
            observed={pool[0]: {"ok": False, "error": "HTTP 503"}, pool[1]: {"ok": False}},
        ),
    ]
    reviews = [
        engine.review(models, [model["id"] for model in models], today, changes, "2026-12-01"),
        engine.review(models, pool, today),
    ]
    found = []
    for lang in ("en", "zh"):
        found += [{"kind": "route", "result": result, "lang": lang} for result in routes]
        found += [{"kind": "review", "result": result, "lang": lang} for result in reviews]

    def ours(case: dict[str, Any]) -> Any:
        result, lang = case["result"], case["lang"]
        if case["kind"] == "review":
            return briefs.review_lines(result, TEXTS, lang)
        steps = [result["primary"], *result["fallbacks"]]
        return {
            "why": [briefs.route_why(step, TEXTS, lang) for step in steps],
            "warnings": [briefs.route_warning(item, TEXTS, lang) for item in result["warnings"]],
            "excluded": [briefs.route_excluded(item, TEXTS, lang) for item in result["excluded"]],
        }

    shared = tmp_path / "cases.json"
    payload = {"texts": TEXTS, "dimensions": DIMENSION_LABELS, "cases": found}
    shared.write_text(json.dumps(payload), encoding="utf-8")
    script = Path(__file__).with_name("briefs_parity.js")
    done = subprocess.run(
        [node, str(script), str(shared)], capture_output=True, text=True, check=True
    )
    theirs = json.loads(done.stdout)
    codes = set()
    for case, browser in zip(found, theirs, strict=True):
        mine = ours(case)
        assert mine == browser, case["kind"]
        # No placeholder is left unfilled, and no empty value leaks into a sentence.
        text = json.dumps(mine, ensure_ascii=False)
        assert "{" not in text.replace('{"', "").replace("[{", "").replace(", {", "")
        assert "None" not in text and "null" not in text and "undefined" not in text
        if case["kind"] == "review":
            codes |= {line["code"] for item in mine["items"] for line in item["lines"]}
    # The whole catalog exercises every kind of finding the review can make.
    assert {"deprecated", "retired", "changed", "successor", "cheaper_peer"} <= codes
