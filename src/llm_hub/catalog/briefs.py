"""Sentences for what the engine computes: price steps and migration briefs.

Pure functions over engine output and the catalog's bilingual texts. Mirrored by
``llm_hub/static/briefs.js`` for the browser and the Node command line; shared test
cases keep the two equal, so number formatting here is spelled out, not left to locale.
"""

import math
from typing import Any

SYMBOLS = {"USD": "$", "CNY": "¥", "EUR": "€"}
# Statuses of a model that is still callable but no longer the one to move to.
AGING = ("legacy", "deprecated")


def number(value: Any) -> str:
    """A count or factor: whole numbers without a decimal point, thousands grouped."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    if isinstance(value, float) and not value.is_integer():
        return repr(value)
    whole = int(value)
    return f"{whole:,}" if abs(whole) >= 10_000 else str(whole)


def money(value: float, currency: str = "USD") -> str:
    """An amount with two decimals, rounded half up, thousands grouped."""
    cents = math.floor(value * 100 + 0.5)
    return f"{SYMBOLS.get(currency, currency + ' ')}{cents // 100:,}.{cents % 100:02d}"


def rate(value: Any, currency: str) -> str:
    """A price per million tokens, printed as published."""
    return f"{SYMBOLS.get(currency, currency + ' ')}{number(value)}"


def fill(template: str, values: dict[str, Any]) -> str:
    for key, value in values.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def in_list(label: str, lang: str) -> str:
    """A label inside a sentence: English labels lose their capital, acronyms keep it."""
    if lang == "en" and len(label) > 1 and label[0].isupper() and label[1].islower():
        return label[0].lower() + label[1:]
    return label


def cliff_messages(cliffs: list[dict[str, Any]], texts: dict[str, Any], lang: str) -> list[str]:
    """Render ``engine.price_cliffs`` output as sentences."""
    messages = []
    for cliff in cliffs:
        key = f"size_{cliff['state']}" if cliff["kind"] == "size" else cliff["kind"]
        values = {name: number(value) for name, value in cliff.items()}
        messages.append(fill(texts["cliffs"][key][lang], values))
    return messages


def migration_lines(
    migration: dict[str, Any] | None,
    texts: dict[str, Any],
    dimensions: dict[str, dict[str, str]],
    lang: str,
) -> list[dict[str, str]]:
    """Render ``engine.migration`` output as lines: ``{code, tone, text}``.

    ``tone`` is ``warn`` for anything that costs more or takes something away,
    ``good`` for the opposite and ``info`` otherwise. ``dimensions`` maps strength
    ids to their bilingual labels.
    """
    if not migration:
        return []
    words = texts["migration"]
    comma = "、" if lang == "zh" else ", "
    lines: list[dict[str, str]] = []

    def add(code: str, tone: str, **values: Any) -> None:
        lines.append({"code": code, "tone": tone, "text": fill(words[code][lang], values)})

    def named(table: dict[str, dict[str, str]], items: list[str]) -> str:
        return comma.join(in_list(table.get(item, {}).get(lang, item), lang) for item in items)

    add(f"target_{migration['basis']}", "info", to=migration["to"]["name"])
    if migration.get("target_status") in AGING:
        add("target_aging", "warn", to=migration["to"]["name"])

    price = migration["price"]
    if price is None:
        add("price_unknown", "info")
    else:
        before, after = price["from"], price["to"]
        factors = [price["input_factor"], price["output_factor"]]
        values = {
            "input_from": rate(before["input"], before["currency"]),
            "input_to": rate(after["input"], after["currency"]),
            "output_from": rate(before["output"], before["currency"]),
            "output_to": rate(after["output"], after["currency"]),
            "input_factor": number(price["input_factor"]),
            "output_factor": number(price["output_factor"]),
        }
        if all(factor == 1 for factor in factors):
            add("price_same", "info", **values)
        else:
            dearer = any(factor is not None and factor > 1 for factor in factors)
            add("price", "warn" if dearer else "good", **values)

    cost = migration["cost"]
    if cost and cost["factor"] is not None and cost["factor"] != 1:
        add(
            "cost",
            "warn" if cost["factor"] > 1 else "good",
            **{
                "from": money(cost["from_monthly_usd"]),
                "to": money(cost["to_monthly_usd"]),
                "factor": number(cost["factor"]),
            },
        )

    for field, code in (("context", "context"), ("max_output", "output")):
        before, after = migration[field]["from"], migration[field]["to"]
        if before is None or after is None or before == after:
            continue
        smaller = after < before
        add(
            f"{code}_smaller" if smaller else f"{code}_larger",
            "warn" if smaller else "good",
            **{"from": number(before), "to": number(after)},
        )

    if migration["inputs_lost"]:
        add("inputs_lost", "warn", items=named(texts["inputs"], migration["inputs_lost"]))
    if migration["features_lost"]:
        add("features_lost", "warn", items=named(texts["features"], migration["features_lost"]))
    if migration["strengths_lost"]:
        add("strengths_lost", "warn", items=named(dimensions, migration["strengths_lost"]))

    for field, table in (("inputs", texts["inputs"]), ("features", texts["features"])):
        if migration[f"{field}_gained"]:
            add(f"{field}_gained", "good", items=named(table, migration[f"{field}_gained"]))
    if migration["strengths_gained"]:
        add("strengths_gained", "good", items=named(dimensions, migration["strengths_gained"]))

    index = migration["index"]
    if index["from"] is not None and index["to"] is not None and index["from"] != index["to"]:
        add(
            "index",
            "good" if index["to"] > index["from"] else "warn",
            **{"from": number(index["from"]), "to": number(index["to"])},
        )

    add("not_covered", "info")
    return lines


def _separator(lang: str) -> str:
    return "、" if lang == "zh" else ", "


def route_why(step: dict[str, Any], texts: dict[str, Any], lang: str) -> list[str]:
    """Why a step of ``engine.route`` stands where it does, one sentence per reason."""
    table = texts["route"]
    lines = []
    for reason in step.get("why") or []:
        values = {
            **reason,
            "spread": table["spread"][reason["for"]][lang] if "for" in reason else "",
            "past": _separator(lang).join(reason.get("past") or []),
        }
        lines.append(fill(table["why"][reason["code"]][lang], values))
    return lines


def route_warning(warning: dict[str, Any], texts: dict[str, Any], lang: str) -> str:
    return fill(texts["route"]["warnings"][warning["code"]][lang], warning)


def route_excluded(item: dict[str, Any], texts: dict[str, Any], lang: str) -> str:
    """Why a model was left out of a route."""
    table = texts["route"]
    detail = item.get("detail")
    values = {
        "unmet": _separator(lang).join(
            table["constraints"][name][lang] for name in item.get("unmet") or []
        ),
        "detail": ("（" + str(detail) + "）" if lang == "zh" else f" ({detail})") if detail else "",
    }
    return fill(table["excluded"][item["reason"]][lang], values)


def review_lines(result: dict[str, Any], texts: dict[str, Any], lang: str) -> dict[str, Any]:
    """Render ``engine.review`` as a headline, lines per model and a list of new models."""
    table = texts["review"]

    def sentence(finding: dict[str, Any]) -> str:
        code = finding["code"]
        values: dict[str, Any] = {}
        if code in ("retired", "deprecated", "legacy"):
            target = finding.get("replacement")
            values["target"] = (
                fill(table["targets"][finding["basis"]][lang], target) if target else ""
            )
            values["retires"] = finding.get("retires")
            values["days_left"] = finding.get("days_left")
            if code == "deprecated" and not finding.get("retires"):
                code = "deprecated_undated"
        elif code == "changed":
            values = {"date": finding["date"], "summary": finding["summary"][lang]}
        elif code in ("successor", "cheaper_peer"):
            values = {
                **finding["model"],
                "from": number(finding["index"]["from"]),
                "to": number(finding["index"]["to"]),
                "saving": finding["saving_percent"],
            }
            if code == "successor" and finding["saving_percent"] > 0:
                code = "successor_cheaper"
        else:
            values = {"verified": finding.get("verified") or ""}
        return fill(table["findings"][code][lang], values)

    summary = result["summary"]
    return {
        "headline": fill(
            table["summary"]["attention" if result["attention"] else "clear"][lang], summary
        ),
        "items": [
            {
                "query": item["query"],
                "name": item["model"]["name"] if item["model"] else item["query"],
                "lines": [
                    {"code": finding["code"], "tone": finding["tone"], "text": sentence(finding)}
                    for finding in item["findings"]
                ],
            }
            for item in result["items"]
        ],
        "new_models": [
            fill(
                table["summary"]["new_model"][lang],
                {"date": entry["date"], "summary": entry["summary"][lang]},
            )
            for entry in result["new_models"]
        ],
    }

