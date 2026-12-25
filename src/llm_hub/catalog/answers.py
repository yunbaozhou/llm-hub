"""Answers worked out ahead of time, for readers that can fetch a URL but run no code.

The static site ships the catalog and the decision engine, which is enough for a browser
or a Node process. An agent with only a web-fetch tool cannot run the engine, so the build
also writes the most asked-for answers as plain JSON files:

- ``check/<id>.json``: is this model id safe to call, and what does moving off it change;
- ``decide/<strength>.json``: one model for a strength under each priority;
- ``team.json``: a model for each agent role.

Every file carries both languages and the date it was computed for.
"""

from typing import Any

from llm_hub.catalog import briefs, engine

LANGUAGES = ("en", "zh")
GENERAL = "general"


def _both(render: Any) -> dict[str, Any]:
    return {lang: render(lang) for lang in LANGUAGES}


def _explain(reasons: list[dict[str, Any]], texts: dict[str, Any]) -> dict[str, list[str]]:
    def sentence(reason: dict[str, Any], lang: str) -> str:
        values = {key: briefs.number(value) for key, value in reason.items()}
        return briefs.fill(texts["reasons"][reason["code"]][lang], values)

    return _both(lambda lang: [sentence(reason, lang) for reason in reasons])


def _entry(item: dict[str, Any] | None) -> dict[str, Any] | None:
    """A model beside an answer: who it is, what backs it, what it costs."""
    if not item:
        return None
    cost = item.get("cost")
    return {
        "id": item["id"],
        "slug": item["slug"],
        "name": item["name"],
        "provider": item["provider"],
        "provider_name": item["provider_name"],
        "index": item.get("index"),
        "evidence": [
            {
                "dimension": claim["dimension"],
                "basis": claim["basis"],
                "summary": claim["summary"],
                "evidence_url": claim["evidence_url"],
                "source_name": claim["source_name"],
            }
            for claim in item.get("matched", [])
        ],
        "monthly_usd": cost["monthly_usd"] if cost else None,
    }


def decision_view(decision: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    priorities = {item["id"]: item for item in document["priorities"]}
    return {
        "rule": priorities[decision["priority"]]["rule"],
        "coverage": decision["coverage"],
        "considered": decision["considered"],
        "pick": _entry(decision["pick"]),
        "explanation": _explain(decision["reasons"], document["texts"]),
        "cheaper": _entry(decision["alternatives"].get("cheaper")),
        "stronger": _entry(decision["alternatives"].get("stronger")),
        "fallbacks": [_entry(item) for item in decision["fallbacks"]],
    }


def check_view(model: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    texts = document["texts"]
    labels = {item["id"]: item["label"] for item in document["dimensions"]}
    result = engine.check(document["models"], model["slug"], document["today"])
    alternatives, migration = result.pop("alternatives"), result.pop("migration")
    result.pop("query", None)
    view: dict[str, Any] = {
        "as_of": document["today"],
        **result,
        "message": texts["verdicts"][result["verdict"]],
        "ids": sorted({item["id"] for item in model["call"]}),
        # The provider's own page of deprecations and migration advice, when one is on record.
        "notice": document.get("lifecycle_sources", {}).get(model["provider"])
        if result["verdict"] != "current"
        else None,
        "use_instead": None,
        "migration": None,
    }
    if alternatives and alternatives["pick"]:
        chosen = decision_view(alternatives, document)
        view["use_instead"] = {
            key: chosen[key] for key in ("rule", "pick", "explanation", "fallbacks")
        }
    if migration:
        view["migration"] = {
            **migration,
            "brief": _both(lambda lang: briefs.migration_lines(migration, texts, labels, lang)),
        }
    return view


def static_answers(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Relative path (below ``api/``) -> JSON payload, for one catalog document."""
    models, today = document["models"], document["today"]
    workload = document["reference_workload"]
    files: dict[str, dict[str, Any]] = {}

    for model in models:
        payload = check_view(model, document)
        for name in {item["id"] for item in model["call"]} | {model["slug"]}:
            if "/" not in name:
                files[f"check/{name}.json"] = payload

    subjects = [(GENERAL, [], {"en": "General capability", "zh": "综合能力"})]
    subjects += [(item["id"], [item["id"]], item["label"]) for item in document["dimensions"]]
    index = []
    for name, wanted, label in subjects:
        answers = {
            priority: decision_view(engine.decide(models, wanted, today, priority), document)
            for priority in engine.PRIORITIES
        }
        files[f"decide/{name}.json"] = {
            "as_of": today,
            "strength": name,
            "label": label,
            "workload": workload,
            "priorities": answers,
        }
        index.append(
            {
                "strength": name,
                "label": label,
                "file": f"decide/{name}.json",
                "picks": {
                    priority: answer["pick"]["id"] if answer["pick"] else None
                    for priority, answer in answers.items()
                },
            }
        )
    files["decide/index.json"] = {"as_of": today, "workload": workload, "answers": index}

    plan = engine.plan_team(models, document["roles"], today)
    roles = {item["id"]: item for item in document["roles"]}
    files["team.json"] = {
        "as_of": today,
        "workload": workload,
        "roles": [
            {
                "role": item["role"],
                "label": roles[item["role"]]["label"],
                "strengths": roles[item["role"]]["strengths"],
                "priority": item["decision"]["priority"],
                **decision_view(item["decision"], document),
            }
            for item in plan
        ],
        "routing": {
            "source": "LLM Hub",
            "routes": {
                item["role"]: {
                    "model": item["decision"]["pick"]["id"],
                    "provider": item["decision"]["pick"]["provider"],
                    "fallbacks": [
                        {"model": step["id"], "provider": step["provider"]}
                        for step in item["decision"]["fallbacks"]
                    ],
                }
                for item in plan
                if item["decision"]["pick"]
            },
        },
    }
    return files
