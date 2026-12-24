/* Decision engine for the browser: a line-for-line port of llm_hub/catalog/engine.py.
   Both run the same rules on the same catalog document; shared test cases in
   tests/test_engine.py keep them in step. Change one, change the other. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.LLMHubEngine = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const BASIS_WEIGHT = { benchmark: 3, provider_declared: 2, rule_derived: 1 };
  const SUGGESTABLE = ["active", "preview"];
  const CALLABLE = ["active", "preview", "legacy", "deprecated"];
  const PRIORITIES = ["quality", "balanced", "budget"];
  const REFERENCE_WORKLOAD = { input_tokens: 3000, output_tokens: 1000, requests: 1000, cached_fraction: 0 };
  const MIN_MEASURED = 3;
  const REFERENCE_RATES = { USD: 1.0, CNY: 7.0 };

  function normalize(identifier) {
    let value = String(identifier).toLowerCase().split("/").pop();
    value = value.replace(/:[a-z0-9-]+$/, "");
    value = value.replace(/-(20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$/, "");
    return value.replace(/[^a-z0-9]+/g, "");
  }

  function bestClaims(model) {
    const best = {};
    for (const claim of model.strengths) {
      const current = best[claim.dimension];
      if (!current || BASIS_WEIGHT[claim.basis] > BASIS_WEIGHT[current.basis]) best[claim.dimension] = claim;
    }
    return best;
  }

  function recency(model) {
    const verified = model.verified || "";
    const released = model.released || "";
    return verified > released ? verified : released;
  }

  function toUsd(amount, currency) {
    const rate = REFERENCE_RATES[currency];
    return amount == null || rate == null ? null : amount / rate;
  }

  function eligible(model, constraints) {
    if (!SUGGESTABLE.includes(model.status)) return false;
    if (model.archived && !constraints.include_stale) return false;
    if (constraints.provider && model.provider !== constraints.provider) return false;
    if (constraints.exclude && constraints.exclude.includes(model.slug)) return false;
    if (constraints.min_context && (model.context || 0) < constraints.min_context) return false;
    const inputs = model.inputs || [];
    if ((constraints.inputs || []).some((item) => !inputs.includes(item))) return false;
    if ((constraints.features || []).some((item) => !model.features.includes(item))) return false;
    const openWeights = constraints.open_weights;
    if (openWeights != null && (model.weights === "open") !== openWeights) return false;
    const ceiling = constraints.max_input_price;
    if (ceiling != null) {
      const price = model.price;
      const first = price ? toUsd(price.tiers[0].input, price.currency) : null;
      if (first == null || first > ceiling) return false;
    }
    return true;
  }

  function match(model, wanted) {
    const claims = bestClaims(model);
    return wanted.filter((dimension) => claims[dimension]).map((dimension) => claims[dimension]);
  }

  const weightOf = (claims) => claims.reduce((sum, claim) => sum + BASIS_WEIGHT[claim.basis], 0);
  const descending = (a, b) => (a < b ? 1 : a > b ? -1 : 0);
  const ascending = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  function rank(models, wanted, constraints) {
    constraints = constraints || {};
    const useIndex = wanted.length === 0 || wanted.includes("overall_intelligence");
    const entries = [];
    for (const model of models) {
      if (!eligible(model, constraints)) continue;
      const matched = match(model, wanted);
      if (wanted.length && !matched.length) continue;
      entries.push({ model, matched, weight: weightOf(matched) });
    }
    return entries.sort(
      (a, b) =>
        b.matched.length - a.matched.length ||
        b.weight - a.weight ||
        (useIndex ? (b.model.index || 0) - (a.model.index || 0) : 0) ||
        descending(recency(a.model), recency(b.model)) ||
        ascending(a.model.name, b.model.name)
    );
  }

  function first(conditions, keys, fallback) {
    for (const name of keys) if (conditions[name] != null) return conditions[name];
    return fallback;
  }

  function pickTier(price, inputTokens, today) {
    for (const tier of price.tiers) {
      const conditions = tier.conditions || {};
      const low = first(conditions, ["min_input_tokens", "min_prompt_tokens", "min_tokens"], 0);
      const high = first(conditions, ["max_input_tokens", "max_prompt_tokens", "max_tokens"], null);
      if (inputTokens < low || (high != null && inputTokens > high)) continue;
      if (conditions.effective_from && today < conditions.effective_from) continue;
      if (conditions.effective_until && today > conditions.effective_until) continue;
      return tier;
    }
    return price.tiers[0];
  }

  function estimateCost(model, workload, today) {
    const price = model.price;
    if (!price || !price.tiers.length) return null;
    const tier = pickTier(price, workload.input_tokens, today);
    if (tier.input == null || tier.output == null) return null;
    const cached = Math.min(Math.max(workload.cached_fraction || 0, 0), 1);
    const cachedRate = tier.cached != null ? tier.cached : tier.input;
    const inputCost = (workload.input_tokens * ((1 - cached) * tier.input + cached * cachedRate)) / 1e6;
    const outputCost = (workload.output_tokens * tier.output) / 1e6;
    const perRequest = inputCost + outputCost;
    const monthly = perRequest * workload.requests;
    const notes = [];
    if (price.tiers.length > 1) notes.push("tiered");
    if (price.tiers.some((item) => (item.conditions || {}).window)) notes.push("peak_pricing");
    if ((tier.conditions || {}).note) notes.push("starting_price");
    if (price.currency !== "USD") notes.push("converted");
    return {
      currency: price.currency,
      tier: tier.name,
      per_request: perRequest,
      monthly,
      monthly_usd: toUsd(monthly, price.currency),
      notes,
    };
  }

  function costTable(models, workload, today, wanted, constraints) {
    const rows = [];
    for (const entry of rank(models, wanted || [], constraints)) {
      const cost = estimateCost(entry.model, workload, today);
      if (!cost || cost.monthly_usd == null) continue;
      rows.push({ model: entry.model, matched: entry.matched, cost });
    }
    return rows.sort((a, b) => a.cost.monthly_usd - b.cost.monthly_usd || ascending(a.model.name, b.model.name));
  }

  const usd = (entry) => (entry.cost ? entry.cost.monthly_usd : null);

  function minBy(items, key) {
    return items.reduce((best, item) => (key(item) < key(best) ? item : best));
  }

  function brief(model) {
    return {
      id: model.id,
      slug: model.slug,
      name: model.name,
      provider: model.provider,
      provider_name: model.provider_name,
    };
  }

  function toEntry(entry) {
    return {
      ...brief(entry.model),
      matched: entry.matched,
      evidence_weight: entry.weight,
      index: entry.model.index == null ? null : entry.model.index,
      cost: entry.cost == null ? null : entry.cost,
      context: entry.model.context == null ? null : entry.model.context,
    };
  }

  function decide(models, wanted, today, priority, constraints, workload) {
    priority = PRIORITIES.includes(priority) ? priority : "balanced";
    const load = workload || REFERENCE_WORKLOAD;
    const ranked = rank(models, wanted, constraints);
    const result = {
      priority,
      wanted,
      workload: load,
      workload_is_reference: !workload,
      pick: null,
      coverage: "none",
      reasons: [],
      alternatives: {},
      fallbacks: [],
      ranking: [],
      considered: ranked.length,
    };
    if (!ranked.length) {
      result.reasons.push({ code: "no_candidates" });
      return result;
    }
    const top = ranked[0].matched.length;
    for (const entry of ranked) entry.cost = estimateCost(entry.model, load, today);
    // Evidence strength, then the independent index, then recency.
    const byQuality = (a, b) =>
      b.weight - a.weight ||
      (b.model.index || 0) - (a.model.index || 0) ||
      descending(recency(a.model), recency(b.model)) ||
      ascending(a.model.name, b.model.name);
    const byCost = (a, b) => {
      const left = usd(a);
      const right = usd(b);
      if (left == null || right == null) return (left == null) - (right == null);
      return left - right;
    };
    const cheapestFirst = (a, b) => byCost(a, b) || byQuality(a, b);
    const pool = ranked.filter((entry) => entry.matched.length === top).sort(byQuality);
    result.coverage = !wanted.length ? "unrequested" : top === wanted.length ? "full" : "partial";
    if (result.coverage === "partial") result.reasons.push({ code: "partial_coverage", matched: top, wanted: wanted.length });

    const priced = pool.filter((entry) => usd(entry) != null);
    const tied = pool.filter((entry) => entry.weight === pool[0].weight);
    const measured = pool.filter((entry) => entry.model.index != null);
    let ordered;
    if (priority === "quality") {
      ordered = pool;
      result.reasons.push({ code: "strongest_evidence" });
      if (tied.length > 1) {
        const index = pool[0].model.index;
        result.reasons.push(index != null ? { code: "highest_index", index, tied: tied.length } : { code: "tied_recent", tied: tied.length });
      }
    } else if (priority === "budget") {
      ordered = pool.slice().sort(cheapestFirst);
      result.reasons.push({ code: priced.length ? "cheapest_meeting_all" : "no_prices" });
    } else if (measured.length >= MIN_MEASURED) {
      // Balanced: the cheapest of the top third by evidence and independent index.
      const size = Math.ceil(measured.length / 3);
      const tier = measured.slice(0, size).sort(cheapestFirst);
      ordered = tier.concat(pool.filter((entry) => !tier.includes(entry)));
      result.reasons.push({ code: usd(tier[0]) != null ? "cheapest_in_top_tier" : "top_tier", tier: size, measured: measured.length });
    } else {
      ordered = tied.slice().sort(cheapestFirst).concat(pool.filter((entry) => !tied.includes(entry)));
      result.reasons.push({ code: usd(ordered[0]) != null ? "cheapest_among_strongest" : "strongest_evidence" });
    }
    const pick = ordered[0];
    const unpriced = pool.length - priced.length;
    if (unpriced && priority !== "quality") result.reasons.push({ code: "unpriced_skipped", count: unpriced });
    const lower = ranked.filter((entry) => entry.matched.length < top).sort(byQuality);
    result.ranking = ordered.concat(lower).map(toEntry);

    const rest = ordered.filter((entry) => entry !== pick);
    const pickCost = usd(pick);
    const cheaper = rest.filter((entry) => pickCost != null && usd(entry) != null && usd(entry) < pickCost);
    const stronger = rest.filter(
      (entry) =>
        entry.weight > pick.weight ||
        (entry.weight === pick.weight && (entry.model.index || 0) > (pick.model.index || 0))
    );
    if (cheaper.length) result.alternatives.cheaper = toEntry(minBy(cheaper, usd));
    if (stronger.length) result.alternatives.stronger = toEntry(stronger[0]);
    const providers = new Set([pick.model.provider]);
    for (const entry of rest.concat(lower)) {
      if (providers.has(entry.model.provider)) continue;
      providers.add(entry.model.provider);
      result.fallbacks.push(toEntry(entry));
      if (result.fallbacks.length === 2) break;
    }
    result.pick = toEntry(pick);
    return result;
  }

  function planTeam(models, roles, today, constraints, workload, priority) {
    return roles.map((role) => ({
      role: role.id,
      decision: decide(models, role.strengths, today, priority || role.priority, constraints, workload),
    }));
  }

  function resolve(models, identifier) {
    const lowered = String(identifier).toLowerCase();
    let exact = models.filter(
      (model) => lowered === model.slug || model.call.some((item) => lowered === item.id.toLowerCase())
    );
    if (!exact.length) {
      const key = normalize(identifier);
      exact = models.filter(
        (model) =>
          key &&
          (key === normalize(model.name) ||
            key === normalize(model.slug) ||
            model.call.some((item) => key === normalize(item.id)))
      );
    }
    if (!exact.length) return null;
    return exact
      .map((model, order) => ({ model, order }))
      .sort(
        (a, b) =>
          Number(a.model.archived) - Number(b.model.archived) ||
          descending(recency(a.model), recency(b.model)) ||
          a.order - b.order
      )[0].model;
  }

  function daysBetween(start, end) {
    const parse = (value) => Date.UTC(+value.slice(0, 4), +value.slice(5, 7) - 1, +value.slice(8, 10));
    return Math.round((parse(end) - parse(start)) / 86400000);
  }

  function check(models, identifier, today) {
    const model = resolve(models, identifier);
    if (!model) return { query: identifier, found: false, verdict: "unknown" };
    const status = model.status;
    let verdict = status;
    if (status === "retired") verdict = "retired";
    else if (status === "deprecated") verdict = "deprecated";
    else if (SUGGESTABLE.includes(status)) verdict = ["fresh", "aging"].includes(model.fresh) ? "current" : "unverified";
    const replacement = model.replaced_by ? resolve(models, model.replaced_by) : null;
    let dimensions = model.strengths.filter((claim) => claim.basis !== "rule_derived").map((claim) => claim.dimension);
    if (!dimensions.length) dimensions = model.strengths.map((claim) => claim.dimension);
    dimensions = [...new Set(dimensions)];
    const alternatives =
      verdict !== "current" ? decide(models, dimensions, today, "balanced", { exclude: [model.slug] }) : null;
    return {
      query: identifier,
      found: true,
      verdict,
      callable: CALLABLE.includes(status),
      model: brief(model),
      status,
      deprecated: model.deprecated || null,
      retires: model.retires || null,
      days_left: model.retires ? daysBetween(today, model.retires) : null,
      replaced_by: model.replaced_by || null,
      replacement: replacement ? brief(replacement) : null,
      alternatives,
    };
  }

  function lifecycleCalendar(models, today) {
    const rows = [];
    for (const model of models) {
      if (!["deprecated", "retired"].includes(model.status) && !model.retires) continue;
      const replacement = model.replaced_by ? resolve(models, model.replaced_by) : null;
      rows.push({
        model: brief(model),
        status: model.status,
        deprecated: model.deprecated || null,
        retires: model.retires || null,
        days_left: model.retires ? daysBetween(today, model.retires) : null,
        replaced_by: model.replaced_by || null,
        replacement: replacement ? brief(replacement) : null,
      });
    }
    const upcoming = (row) => row.days_left != null && row.days_left >= 0;
    return rows.sort(
      (a, b) =>
        Number(!upcoming(a)) - Number(!upcoming(b)) ||
        (upcoming(a) ? ascending(a.retires || "", b.retires || "") : descending(a.retires || "", b.retires || "")) ||
        ascending(a.model.name, b.model.name)
    );
  }

  return {
    BASIS_WEIGHT,
    REFERENCE_WORKLOAD,
    REFERENCE_RATES,
    PRIORITIES,
    normalize,
    bestClaims,
    eligible,
    rank,
    pickTier,
    estimateCost,
    costTable,
    decide,
    planTeam,
    resolve,
    check,
    lifecycleCalendar,
    brief,
  };
});
