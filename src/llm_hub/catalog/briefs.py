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
