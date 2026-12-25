"""Decision engine: pick a model, price a workload, staff an agent team, check an id.

Every function here is pure and works on the catalog document (see
``IntelService.catalog``), so the same rules run in three places: the REST
API, the MCP server, and the browser (``static/engine.js`` is a line-for-line
port, held to this module by shared test cases).

The engine never scores models. It orders them by how much evidence backs the
strengths you asked for and, when you say price matters, by what your workload
would cost. Each decision returns the rule that produced it.
"""

import re
from datetime import date
from typing import Any

BASIS_WEIGHT = {"benchmark": 3, "provider_declared": 2, "rule_derived": 1}
SUGGESTABLE = ("active", "preview")
CALLABLE = ("active", "preview", "legacy", "deprecated")
PRIORITIES = ("quality", "balanced", "budget")
# Used to compare prices when the caller gives no workload: one thousand
# requests a month of 3,000 input and 1,000 output tokens.
REFERENCE_WORKLOAD = {
    "input_tokens": 3000,
    "output_tokens": 1000,
    "requests": 1000,
    "cached_fraction": 0,
}
# The balanced rule needs at least this many candidates with an independent index,
# and always keeps at least this many in its top tier so it differs from "quality".
MIN_MEASURED = 3
MIN_TIER = 2
# A request within this share of a size threshold is "near" it; price rises taking
# effect within this many days are reported.
CLIFF_NEAR = 0.8
CLIFF_DAYS = 90
# Fixed reference rates for putting prices side by side; not live exchange rates.
REFERENCE_RATES = {"USD": 1.0, "CNY": 7.0}
_VARIANT = re.compile(r":[a-z0-9-]+$")
_DATE_SUFFIX = re.compile(r"-(20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize(identifier: str) -> str:
    """Reduce a model id to a comparable key."""
    value = str(identifier).lower().split("/")[-1]
    value = _VARIANT.sub("", value)
    value = _DATE_SUFFIX.sub("", value)
    return _NON_ALNUM.sub("", value)


def interpret_task(text: str, keywords: dict[str, list[str]]) -> list[str]:
    """Map a free-text task to strength ids, in the order ``keywords`` lists them.

    ``keywords`` is the catalog's ``task_keywords``. A keyword written in Latin letters
    must start a word ("voice" does not find "invoice"). A longer one may be a stem
    ("summar" finds "summarize"); one of four letters or fewer must be the whole word,
    give or take a common ending ("repo" finds "repos", not "report"). Any other
    keyword matches anywhere. The result is a starting point the caller can correct.
    """
    lowered = str(text).lower()
    return [
        dimension
        for dimension, words in keywords.items()
        if any(_mentions(lowered, word) for word in words)
    ]


_SHORT_WORD = 4
_WORD_ENDINGS = "(?:s|es|d|[a-z]?ed|[a-z]?ing|er|ers|ion|ions|ation|ations|e)?"


def _mentions(lowered: str, word: str) -> bool:
    if not re.fullmatch(r"[a-z0-9][a-z0-9 .+#/-]*", word):
        return word in lowered
    tail = _WORD_ENDINGS + "(?:$|[^a-z0-9])" if len(word) <= _SHORT_WORD else ""
    return re.search("(?:^|[^a-z0-9])" + re.escape(word) + tail, lowered) is not None


def best_claims(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Strongest claim per dimension."""
    best: dict[str, dict[str, Any]] = {}
    for claim in model["strengths"]:
        current = best.get(claim["dimension"])
        if current is None or BASIS_WEIGHT[claim["basis"]] > BASIS_WEIGHT[current["basis"]]:
            best[claim["dimension"]] = claim
    return best


def recency(model: dict[str, Any]) -> str:
    return max(model.get("verified") or "", model.get("released") or "")


def to_usd(amount: float | None, currency: str) -> float | None:
    rate = REFERENCE_RATES.get(currency)
    return None if amount is None or rate is None else amount / rate


def unmet(model: dict[str, Any], constraints: dict[str, Any]) -> list[str]:
    """Names of the hard constraints this model fails."""
    failed = []
    if constraints.get("provider") and model["provider"] != constraints["provider"]:
        failed.append("provider")
    if constraints.get("exclude") and model["slug"] in constraints["exclude"]:
        failed.append("exclude")
    if constraints.get("only") is not None and model["slug"] not in constraints["only"]:
        failed.append("only")
    if constraints.get("min_context") and (model.get("context") or 0) < constraints["min_context"]:
        failed.append("min_context")
    inputs = model.get("inputs") or []
    if any(item not in inputs for item in constraints.get("inputs") or []):
        failed.append("inputs")
    if any(item not in model["features"] for item in constraints.get("features") or []):
        failed.append("features")
    open_weights = constraints.get("open_weights")
    if open_weights is not None and (model["weights"] == "open") != open_weights:
        failed.append("open_weights")
    ceiling = constraints.get("max_input_price")
    if ceiling is not None:
        price = model.get("price")
        first = to_usd(price["tiers"][0]["input"], price["currency"]) if price else None
        if first is None or first > ceiling:
            failed.append("max_input_price")
    return failed


def eligible(model: dict[str, Any], constraints: dict[str, Any]) -> bool:
    if model["status"] not in SUGGESTABLE:
        return False
    if model["archived"] and not constraints.get("include_stale"):
        return False
    return not unmet(model, constraints)


def match(model: dict[str, Any], wanted: list[str]) -> list[dict[str, Any]]:
    claims = best_claims(model)
    return [claims[dimension] for dimension in wanted if dimension in claims]


def weight_of(claims: list[dict[str, Any]]) -> int:
    return sum(BASIS_WEIGHT[claim["basis"]] for claim in claims)


def rank(
    models: list[dict[str, Any]], wanted: list[str], constraints: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Order eligible models by evidence for the wanted strengths.

    Rule: more wanted strengths evidenced, then stronger evidence, then (only when
    nothing or general intelligence is requested) the independent general index,
    then the most recently released or verified, then name.
    """
    constraints = constraints or {}
    use_index = not wanted or "overall_intelligence" in wanted
    entries = []
    for model in models:
        if not eligible(model, constraints):
            continue
        matched = match(model, wanted)
        if wanted and not matched:
            continue
        entries.append({"model": model, "matched": matched, "weight": weight_of(matched)})

    def key(entry: dict[str, Any]) -> tuple[Any, ...]:
        model = entry["model"]
        return (
            -len(entry["matched"]),
            -entry["weight"],
            -(model.get("index") or 0) if use_index else 0,
            _descending(recency(model)),
            model["name"],
        )

    return sorted(entries, key=key)


def pick_tier(price: dict[str, Any], input_tokens: float, today: str) -> dict[str, Any]:
    """The price tier that applies to one request of ``input_tokens`` on ``today``."""
    for tier in price["tiers"]:
        conditions = tier.get("conditions") or {}
        low = _first(conditions, ("min_input_tokens", "min_prompt_tokens", "min_tokens"), 0)
        high = _first(conditions, ("max_input_tokens", "max_prompt_tokens", "max_tokens"), None)
        if input_tokens < low or (high is not None and input_tokens > high):
            continue
        if conditions.get("effective_from") and today < conditions["effective_from"]:
            continue
        if conditions.get("effective_until") and today > conditions["effective_until"]:
            continue
        return tier
    return price["tiers"][0]


def estimate_cost(
    model: dict[str, Any], workload: dict[str, Any], today: str
) -> dict[str, Any] | None:
    """Monthly cost of a workload on one model, or None when no price is on record."""
    price = model.get("price")
    if not price or not price["tiers"]:
        return None
    tier = pick_tier(price, workload["input_tokens"], today)
    if tier.get("input") is None or tier.get("output") is None:
        return None
    cached = min(max(workload.get("cached_fraction") or 0, 0), 1)
    cached_rate = tier["cached"] if tier.get("cached") is not None else tier["input"]
    input_cost = (
        workload["input_tokens"] * ((1 - cached) * tier["input"] + cached * cached_rate) / 1e6
    )
    output_cost = workload["output_tokens"] * tier["output"] / 1e6
    per_request = input_cost + output_cost
    monthly = per_request * workload["requests"]
    notes = []
    if len(price["tiers"]) > 1:
        notes.append("tiered")
    if any((item.get("conditions") or {}).get("window") for item in price["tiers"]):
        notes.append("peak_pricing")
    if (tier.get("conditions") or {}).get("note"):
        notes.append("starting_price")
    if price["currency"] != "USD":
        notes.append("converted")
    return {
        "currency": price["currency"],
        "tier": tier["name"],
        "per_request": per_request,
        "monthly": monthly,
        "monthly_usd": to_usd(monthly, price["currency"]),
        "notes": notes,
        "cliffs": price_cliffs(price, workload["input_tokens"], today),
    }


def price_cliffs(price: dict[str, Any], input_tokens: float, today: str) -> list[dict[str, Any]]:
    """Points where this price jumps, as they bear on a request of ``input_tokens``.

    - ``size``: a larger request is billed at a higher tier. Reported when the request
      is already above the threshold, or within ``CLIFF_NEAR`` of it.
    - ``date``: a higher price takes effect within ``CLIFF_DAYS`` days.
    - ``peak``: a time-of-day window with a higher price.
    Factors are relative to the cheapest tier on record.
    """
    tiers = [tier for tier in price["tiers"] if tier.get("input") and tier.get("output")]
    if len(tiers) < 2:
        return []
    base = min(tiers, key=lambda tier: (tier["input"], tier["output"]))
    cliffs: list[dict[str, Any]] = []
    for tier in tiers:
        if tier is base:
            continue
        conditions = tier.get("conditions") or {}
        factors = {
            "input_factor": round(tier["input"] / base["input"], 2),
            "output_factor": round(tier["output"] / base["output"], 2),
        }
        if factors["input_factor"] <= 1 and factors["output_factor"] <= 1:
            continue
        low = _first(conditions, ("min_input_tokens", "min_prompt_tokens", "min_tokens"), 0)
        if low:
            state = (
                "above"
                if input_tokens >= low
                else "near"
                if input_tokens >= low * CLIFF_NEAR
                else None
            )
            if state:
                # Tiers written as "272,001 and up" read better as "above 272,000".
                at = low - 1 if low % 1000 == 1 else low
                cliffs.append({"kind": "size", "state": state, "at": at, **factors})
        elif conditions.get("effective_from"):
            days = _days_between(today, conditions["effective_from"])
            if 0 < days <= CLIFF_DAYS:
                cliffs.append(
                    {"kind": "date", "from": conditions["effective_from"], "days": days, **factors}
                )
        elif conditions.get("window"):
            cliffs.append({"kind": "peak", "window": conditions["window"], **factors})
    return cliffs


def cost_table(
    models: list[dict[str, Any]],
    workload: dict[str, Any],
    today: str,
    wanted: list[str] | None = None,
    constraints: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Every eligible, priced model with the workload's monthly cost, cheapest first."""
    rows = []
    for entry in rank(models, wanted or [], constraints):
        cost = estimate_cost(entry["model"], workload, today)
        if cost is None or cost["monthly_usd"] is None:
            continue
        rows.append({"model": entry["model"], "matched": entry["matched"], "cost": cost})
    return sorted(rows, key=lambda row: (row["cost"]["monthly_usd"], row["model"]["name"]))


def decide(
    models: list[dict[str, Any]],
    wanted: list[str],
    today: str,
    priority: str = "balanced",
    constraints: dict[str, Any] | None = None,
    workload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Choose one model, with alternatives, a fallback chain and the rule that chose it."""
    priority = priority if priority in PRIORITIES else "balanced"
    load = workload or REFERENCE_WORKLOAD
    ranked = rank(models, wanted, constraints)
    result: dict[str, Any] = {
        "priority": priority,
        "wanted": wanted,
        "workload": load,
        "workload_is_reference": workload is None,
        "pick": None,
        "coverage": "none",
        "reasons": [],
        "alternatives": {},
        "fallbacks": [],
        "ranking": [],
        "considered": len(ranked),
    }
    if not ranked:
        result["reasons"].append({"code": "no_candidates"})
        return result

    for entry in ranked:
        entry["cost"] = estimate_cost(entry["model"], load, today)
    cap = (constraints or {}).get("max_monthly_usd")
    if cap is not None:
        # A model with no price on record cannot be shown to fit a budget.
        within = [entry for entry in ranked if _usd(entry) is not None and _usd(entry) <= cap]
        if len(within) < len(ranked):
            result["reasons"].append(
                {"code": "over_budget", "count": len(ranked) - len(within), "cap": cap}
            )
        ranked = within
        result["considered"] = len(ranked)
        if not ranked:
            result["reasons"].append({"code": "no_candidates"})
            return result
    ordered, lower = _order(ranked, wanted, priority, result)
    pick = ordered[0]
    result["ranking"] = [_entry(entry) for entry in ordered + lower]

    rest = [entry for entry in ordered if entry is not pick]
    pick_cost = _usd(pick)
    cheaper = [
        entry
        for entry in rest
        if pick_cost is not None and _usd(entry) is not None and _usd(entry) < pick_cost
    ]
    stronger = [
        entry
        for entry in rest
        if entry["weight"] > pick["weight"]
        or (
            entry["weight"] == pick["weight"]
            and (entry["model"].get("index") or 0) > (pick["model"].get("index") or 0)
        )
    ]
    if cheaper:
        result["alternatives"]["cheaper"] = _entry(min(cheaper, key=_usd))
    if stronger:
        result["alternatives"]["stronger"] = _entry(stronger[0])
    # Fallbacks come from other providers: first models with the same coverage, then,
    # if those run out, the next best coverage, so an outage never leaves the role empty.
    providers = {pick["model"]["provider"]}
    for entry in rest + lower:
        if entry["model"]["provider"] in providers:
            continue
        providers.add(entry["model"]["provider"])
        result["fallbacks"].append(_entry(entry))
        if len(result["fallbacks"]) == 2:
            break
    result["pick"] = _entry(pick)
    return result


def _by_quality(entry: dict[str, Any]) -> tuple[Any, ...]:
    """Evidence strength, then the independent index, then recency."""
    model = entry["model"]
    return (
        -entry["weight"],
        -(model.get("index") or 0),
        _descending(recency(model)),
        model["name"],
    )


def _cheapest_first(entry: dict[str, Any]) -> tuple[Any, ...]:
    usd = _usd(entry)
    return ((0, usd) if usd is not None else (1, 0)) + _by_quality(entry)


def _order(
    entries: list[dict[str, Any]], wanted: list[str], priority: str, result: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply the priority rule to priced entries.

    Returns the models with the best coverage in the order the rule gives, and the
    models with less coverage behind them. Writes ``coverage`` and ``reasons``.
    """
    top = max(len(entry["matched"]) for entry in entries)
    pool = sorted((entry for entry in entries if len(entry["matched"]) == top), key=_by_quality)
    result["coverage"] = (
        "unrequested"
        if not wanted
        else "none"
        if top == 0
        else "full"
        if top == len(wanted)
        else "partial"
    )
    if result["coverage"] == "partial":
        result["reasons"].append(
            {"code": "partial_coverage", "matched": top, "wanted": len(wanted)}
        )
    elif result["coverage"] == "none":
        result["reasons"].append({"code": "no_evidence"})

    priced = [entry for entry in pool if _usd(entry) is not None]
    tied = [entry for entry in pool if entry["weight"] == pool[0]["weight"]]
    measured = [entry for entry in pool if entry["model"].get("index") is not None]
    if priority == "quality":
        ordered = pool
        result["reasons"].append({"code": "strongest_evidence"})
        if len(tied) > 1:
            index = pool[0]["model"].get("index")
            result["reasons"].append(
                {"code": "highest_index", "index": index, "tied": len(tied)}
                if index is not None
                else {"code": "tied_recent", "tied": len(tied)}
            )
    elif priority == "budget":
        ordered = sorted(pool, key=_cheapest_first)
        result["reasons"].append({"code": "cheapest_meeting_all" if priced else "no_prices"})
    elif len(measured) >= MIN_MEASURED:
        # Balanced: the cheapest of the top third (at least two) by evidence and index.
        size = max(MIN_TIER, -(-len(measured) // 3))
        tier = sorted(measured[:size], key=_cheapest_first)
        ordered = tier + _without(pool, tier)
        result["reasons"].append(
            {
                "code": "cheapest_in_top_tier" if _usd(tier[0]) is not None else "top_tier",
                "tier": size,
                "measured": len(measured),
            }
        )
    else:
        ordered = sorted(tied, key=_cheapest_first) + _without(pool, tied)
        result["reasons"].append(
            {
                "code": "cheapest_among_strongest"
                if _usd(ordered[0]) is not None
                else "strongest_evidence"
            }
        )
    unpriced = len(pool) - len(priced)
    if unpriced and priority != "quality":
        result["reasons"].append({"code": "unpriced_skipped", "count": unpriced})
    lower = sorted((entry for entry in entries if len(entry["matched"]) < top), key=_by_quality)
    return ordered, lower


def route(
    models: list[dict[str, Any]],
    candidates: list[str],
    wanted: list[str],
    today: str,
    priority: str = "balanced",
    constraints: dict[str, Any] | None = None,
    workload: dict[str, Any] | None = None,
    diversify: bool = True,
) -> dict[str, Any]:
    """Order the caller's own models: which to use first, which to fall back to.

    Unlike ``decide`` this never looks outside the given list and never drops a
    usable model: every model that can still be called and meets the hard
    constraints gets a place. Models in service are ordered by the priority rule;
    with ``diversify`` each fallback step changes provider when another provider is
    left, so one provider's outage does not take out two steps in a row. Deprecated
    models go last. Unknown ids, retired models and models that fail a hard
    constraint are returned in ``excluded`` with the reason.
    """
    priority = priority if priority in PRIORITIES else "balanced"
    constraints = constraints or {}
    load = workload or REFERENCE_WORKLOAD
    result: dict[str, Any] = {
        "priority": priority,
        "wanted": wanted,
        "workload": load,
        "workload_is_reference": workload is None,
        "primary": None,
        "fallbacks": [],
        "excluded": [],
        "coverage": "none",
        "reasons": [],
        "warnings": [],
        "suggestion": None,
    }
    current: list[dict[str, Any]] = []
    leaving: list[dict[str, Any]] = []
    seen: set[str] = set()
    for identifier in candidates:
        model = resolve(models, identifier)
        if model is None:
            result["excluded"].append({"query": identifier, "reason": "unknown"})
            continue
        if model["slug"] in seen:
            continue
        seen.add(model["slug"])
        if model["status"] not in CALLABLE:
            result["excluded"].append(
                {
                    "query": identifier,
                    "reason": "retired",
                    "model": brief(model),
                    "replaced_by": model.get("replaced_by"),
                }
            )
            continue
        failed = unmet(model, constraints)
        if failed:
            result["excluded"].append(
                {
                    "query": identifier,
                    "reason": "constraint",
                    "model": brief(model),
                    "unmet": failed,
                }
            )
            continue
        matched = match(model, wanted)
        entry = {
            "model": model,
            "matched": matched,
            "weight": weight_of(matched),
            "cost": estimate_cost(model, load, today),
            "query": identifier,
        }
        cap = constraints.get("max_monthly_usd")
        if cap is not None and (_usd(entry) is None or _usd(entry) > cap):
            result["excluded"].append(
                {
                    "query": identifier,
                    "reason": "constraint",
                    "model": brief(model),
                    "unmet": ["max_monthly_usd"],
                }
            )
            continue
        (current if model["status"] in SUGGESTABLE else leaving).append(entry)

    chain: list[dict[str, Any]] = []
    if current:
        ordered, lower = _order(current, wanted, priority, result)
        chain = ordered + lower
        if diversify:
            chain = _alternate_providers(chain)
    elif leaving:
        result["reasons"].append({"code": "only_deprecated"})
    chain += sorted(leaving, key=_by_quality)
    if not chain:
        result["reasons"] = [{"code": "no_candidates"}]
        return result

    steps = []
    for position, entry in enumerate(chain):
        model = entry["model"]
        flags = []
        if wanted and not entry["matched"]:
            flags.append("no_evidence")
        if model["status"] not in SUGGESTABLE:
            flags.append("deprecated")
        elif model["fresh"] == "stale":
            flags.append("unverified")
        if position and chain[position - 1]["model"]["provider"] == model["provider"]:
            flags.append("same_provider")
        steps.append(
            {
                **_entry(entry),
                "query": entry["query"],
                "flags": flags,
                "retires": model.get("retires"),
            }
        )
    result["primary"] = steps[0]
    result["fallbacks"] = steps[1:]

    providers = {entry["model"]["provider"] for entry in chain}
    if len(chain) == 1:
        result["warnings"].append({"code": "no_fallback"})
    elif len(providers) == 1:
        result["warnings"].append({"code": "single_provider"})
    if len(providers) == 1:
        # Name the best model from another provider, so the gap is actionable.
        others = [item["slug"] for item in models if item["provider"] in providers]
        outside = decide(
            models,
            wanted,
            today,
            priority,
            {**constraints, "exclude": others, "only": None},
            workload,
        )
        result["suggestion"] = outside["pick"]
    return result


def _alternate_providers(chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the order, but make each step change provider while another one is left."""
    result = chain[:1]
    rest = chain[1:]
    while rest:
        last = result[-1]["model"]["provider"]
        following = next((entry for entry in rest if entry["model"]["provider"] != last), rest[0])
        result.append(following)
        rest = _without(rest, [following])
    return result


def resolve_slugs(models: list[dict[str, Any]], identifiers: list[str]) -> list[str]:
    """Catalog slugs for the ids that resolve; unknown ids are skipped."""
    found = (resolve(models, identifier) for identifier in identifiers)
    return list(dict.fromkeys(model["slug"] for model in found if model))


def plan_team(
    models: list[dict[str, Any]],
    roles: list[dict[str, Any]],
    today: str,
    constraints: dict[str, Any] | None = None,
    workload: dict[str, Any] | None = None,
    priority: str | None = None,
) -> list[dict[str, Any]]:
    """One decision per agent role. ``priority`` overrides each role's own default."""
    plan = []
    for role in roles:
        decision = decide(
            models,
            role["strengths"],
            today,
            priority or role["priority"],
            constraints,
            workload,
        )
        plan.append({"role": role["id"], "decision": decision})
    return plan


def resolve(models: list[dict[str, Any]], identifier: str) -> dict[str, Any] | None:
    """Find the model an id, slug or name refers to; prefer current records."""
    lowered = str(identifier).lower()
    exact = [
        model
        for model in models
        if lowered == model["slug"] or any(lowered == item["id"].lower() for item in model["call"])
    ]
    if not exact:
        key = normalize(identifier)
        exact = [
            model
            for model in models
            if key
            and (
                key == normalize(model["name"])
                or key == normalize(model["slug"])
                or any(key == normalize(item["id"]) for item in model["call"])
            )
        ]
    if not exact:
        return None
    return sorted(exact, key=lambda model: (model["archived"], _descending(recency(model))))[0]


def check(models: list[dict[str, Any]], identifier: str, today: str) -> dict[str, Any]:
    """Is this model id safe to keep using, and what should replace it if not?"""
    model = resolve(models, identifier)
    if model is None:
        return {"query": identifier, "found": False, "verdict": "unknown"}
    status = model["status"]
    if status == "retired":
        verdict = "retired"
    elif status == "deprecated":
        verdict = "deprecated"
    elif status in SUGGESTABLE:
        verdict = "current" if model["fresh"] in ("fresh", "aging") else "unverified"
    else:
        # A record whose status nobody has confirmed reads as unverified, not as missing.
        verdict = "unverified" if status == "unknown" else status
    replacement = resolve(models, model["replaced_by"]) if model.get("replaced_by") else None
    dimensions = [
        claim["dimension"] for claim in model["strengths"] if claim["basis"] != "rule_derived"
    ] or [claim["dimension"] for claim in model["strengths"]]
    dimensions = list(dict.fromkeys(dimensions))
    alternatives = None
    if verdict != "current":
        alternatives = decide(models, dimensions, today, "balanced", {"exclude": [model["slug"]]})
    # What moving costs: to the provider's named replacement; when the catalog does not
    # hold it, to the same provider's current model for the same strengths (the move most
    # teams make); failing that, to the pick from the whole catalog.
    target, basis = replacement, "official"
    if target is None and alternatives:
        near = decide(
            models,
            dimensions,
            today,
            "balanced",
            {"exclude": [model["slug"]], "provider": model["provider"]},
        )
        for found, name in ((near, "same_provider"), (alternatives, "catalog")):
            if found["pick"]:
                target, basis = resolve(models, found["pick"]["slug"]), name
                break
    lowered = str(identifier).lower()
    exact = next((item for item in model["call"] if item["id"].lower() == lowered), None)
    if exact and exact.get("id_type") == "alias":
        matched_by = "alias"
    else:
        matched_by = "id" if exact or lowered == model["slug"] else "name"
    return {
        "query": identifier,
        "found": True,
        # How the string was recognised: an API id on record, an alias the provider can
        # repoint, or only the model's name.
        "matched_by": matched_by,
        "verdict": verdict,
        "callable": status in CALLABLE,
        "model": brief(model),
        "status": status,
        "deprecated": model.get("deprecated"),
        "retires": model.get("retires"),
        "days_left": _days_between(today, model["retires"]) if model.get("retires") else None,
        "replaced_by": model.get("replaced_by"),
        "replacement": brief(replacement) if replacement else None,
        "alternatives": alternatives,
        "migration": migration(model, target, today, basis)
        if verdict != "current" and target is not None
        else None,
    }


def migration(
    source: dict[str, Any],
    target: dict[str, Any],
    today: str,
    basis: str = "official",
    workload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What changes when moving from one model to another: price, limits, abilities.

    ``basis`` says why this target: ``official`` (the replacement the provider names),
    ``same_provider`` (the provider's current model for the same strengths) or
    ``catalog`` (the pick from every provider). Prices compare the first tier;
    ``cost`` prices the same workload on both.
    """
    load = workload or REFERENCE_WORKLOAD

    def first_tier(model: dict[str, Any]) -> dict[str, Any] | None:
        price = model.get("price")
        if not price or not price["tiers"]:
            return None
        tier = price["tiers"][0]
        return {"currency": price["currency"], "input": tier["input"], "output": tier["output"]}

    def ratio(after: float | None, before: float | None) -> float | None:
        return round(after / before, 2) if after and before else None

    before, after = first_tier(source), first_tier(target)
    comparable = before is not None and after is not None
    old_cost, new_cost = estimate_cost(source, load, today), estimate_cost(target, load, today)
    old_claims, new_claims = best_claims(source), best_claims(target)
    old_inputs, new_inputs = source.get("inputs") or [], target.get("inputs") or []
    return {
        "from": brief(source),
        "to": brief(target),
        "basis": basis,
        "official": basis == "official",
        # A replacement can itself be on its way out; the brief says so.
        "target_status": target.get("status"),
        "price": {
            "from": before,
            "to": after,
            "input_factor": ratio(
                to_usd(after["input"], after["currency"]),
                to_usd(before["input"], before["currency"]),
            ),
            "output_factor": ratio(
                to_usd(after["output"], after["currency"]),
                to_usd(before["output"], before["currency"]),
            ),
        }
        if comparable and before and after
        else None,
        "cost": {
            "from_monthly_usd": old_cost["monthly_usd"],
            "to_monthly_usd": new_cost["monthly_usd"],
            "factor": ratio(new_cost["monthly_usd"], old_cost["monthly_usd"]),
        }
        if old_cost and new_cost
        else None,
        "context": {"from": source.get("context"), "to": target.get("context")},
        "max_output": {"from": source.get("max_output"), "to": target.get("max_output")},
        "index": {"from": source.get("index"), "to": target.get("index")},
        "inputs_lost": [item for item in old_inputs if item not in new_inputs],
        "inputs_gained": [item for item in new_inputs if item not in old_inputs],
        "features_lost": [item for item in source["features"] if item not in target["features"]],
        "features_gained": [item for item in target["features"] if item not in source["features"]],
        "strengths_lost": [item for item in old_claims if item not in new_claims],
        "strengths_gained": [item for item in new_claims if item not in old_claims],
    }


def lifecycle_calendar(models: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """Deprecated and retired models, soonest upcoming retirement first, then most recent."""
    rows = []
    for model in models:
        if model["status"] not in ("deprecated", "retired") and not model.get("retires"):
            continue
        replacement = resolve(models, model["replaced_by"]) if model.get("replaced_by") else None
        rows.append(
            {
                "model": brief(model),
                "status": model["status"],
                "deprecated": model.get("deprecated"),
                "retires": model.get("retires"),
                "days_left": _days_between(today, model["retires"])
                if model.get("retires")
                else None,
                "replaced_by": model.get("replaced_by"),
                "replacement": brief(replacement) if replacement else None,
            }
        )

    def key(row: dict[str, Any]) -> tuple[Any, ...]:
        upcoming = row["days_left"] is not None and row["days_left"] >= 0
        return (
            0 if upcoming else 1,
            row["retires"] or "" if upcoming else _descending(row["retires"] or ""),
            row["model"]["name"],
        )

    return sorted(rows, key=key)


def brief(model: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": model["id"],
        "slug": model["slug"],
        "name": model["name"],
        "provider": model["provider"],
        "provider_name": model["provider_name"],
    }


def _entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        **brief(entry["model"]),
        "matched": entry["matched"],
        "evidence_weight": entry["weight"],
        "index": entry["model"].get("index"),
        "cost": entry.get("cost"),
        "context": entry["model"].get("context"),
    }


def _without(entries: list[dict[str, Any]], taken: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = {id(entry) for entry in taken}
    return [entry for entry in entries if id(entry) not in seen]


def _usd(entry: dict[str, Any]) -> float | None:
    cost = entry.get("cost")
    return cost["monthly_usd"] if cost else None


def _first(conditions: dict[str, Any], keys: tuple[str, ...], default: Any) -> Any:
    for name in keys:
        if conditions.get(name) is not None:
            return conditions[name]
    return default


def _descending(text: str) -> tuple[int, ...]:
    """Sort key that orders strings from high to low."""
    return tuple(-ord(character) for character in text) + (0,)


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end[:10]) - date.fromisoformat(start[:10])).days
