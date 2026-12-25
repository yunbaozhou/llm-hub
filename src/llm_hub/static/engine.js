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
  const CLIFF_NEAR = 0.8;
  const CLIFF_DAYS = 90;
  const MIN_TIER = 2;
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

  // Map a free-text task to strength ids, in the order `keywords` lists them.
  // `keywords` is the catalog's `task_keywords`. Plain substring search.
  // A keyword written in Latin letters must start a word ("voice" does not find "invoice").
  // A longer one may be a stem ("summar" finds "summarize"); one of four letters or fewer must
  // be the whole word, give or take a common ending ("repo" finds "repos", not "report").
  // Any other keyword matches anywhere.
  const SHORT_WORD = 4;
  const WORD_ENDINGS = "(?:s|es|d|[a-z]?ed|[a-z]?ing|er|ers|ion|ions|ation|ations|e)?";
  function mentions(lowered, word) {
    if (!/^[a-z0-9][a-z0-9 .+#/-]*$/.test(word)) return lowered.includes(word);
    const escaped = word.replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&");
    const tail = word.length <= SHORT_WORD ? `${WORD_ENDINGS}(?:$|[^a-z0-9])` : "";
    return new RegExp(`(?:^|[^a-z0-9])${escaped}${tail}`).test(lowered);
  }
  function interpretTask(text, keywords) {
    const lowered = String(text).toLowerCase();
    return Object.keys(keywords).filter((dimension) => keywords[dimension].some((word) => mentions(lowered, word)));
  }

  // Names of the hard constraints this model fails.
  function unmet(model, constraints) {
    const failed = [];
    if (constraints.provider && model.provider !== constraints.provider) failed.push("provider");
    if (constraints.exclude && constraints.exclude.includes(model.slug)) failed.push("exclude");
    if (constraints.only != null && !constraints.only.includes(model.slug)) failed.push("only");
    if (constraints.min_context && (model.context || 0) < constraints.min_context) failed.push("min_context");
    const inputs = model.inputs || [];
    if ((constraints.inputs || []).some((item) => !inputs.includes(item))) failed.push("inputs");
    if ((constraints.features || []).some((item) => !model.features.includes(item))) failed.push("features");
    const openWeights = constraints.open_weights;
    if (openWeights != null && (model.weights === "open") !== openWeights) failed.push("open_weights");
    const ceiling = constraints.max_input_price;
    if (ceiling != null) {
      const price = model.price;
      const first = price ? toUsd(price.tiers[0].input, price.currency) : null;
      if (first == null || first > ceiling) failed.push("max_input_price");
    }
    return failed;
  }

  function eligible(model, constraints) {
    if (!SUGGESTABLE.includes(model.status)) return false;
    if (model.archived && !constraints.include_stale) return false;
    return !unmet(model, constraints).length;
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
      cliffs: priceCliffs(price, workload.input_tokens, today),
    };
  }

  // Points where this price jumps, as they bear on a request of `inputTokens`:
  // a larger request billed at a higher tier ("size"), a higher price taking effect
  // soon ("date"), or a time-of-day window ("peak"). See engine.py.
  function priceCliffs(price, inputTokens, today) {
    const tiers = price.tiers.filter((tier) => tier.input && tier.output);
    if (tiers.length < 2) return [];
    let base = tiers[0];
    for (const tier of tiers) {
      if (tier.input < base.input || (tier.input === base.input && tier.output < base.output)) base = tier;
    }
    const round2 = (value) => Math.round(value * 100) / 100;
    const cliffs = [];
    for (const tier of tiers) {
      if (tier === base) continue;
      const conditions = tier.conditions || {};
      const factors = { input_factor: round2(tier.input / base.input), output_factor: round2(tier.output / base.output) };
      if (factors.input_factor <= 1 && factors.output_factor <= 1) continue;
      const low = first(conditions, ["min_input_tokens", "min_prompt_tokens", "min_tokens"], 0);
      if (low) {
        const state = inputTokens >= low ? "above" : inputTokens >= low * CLIFF_NEAR ? "near" : null;
        // Tiers written as "272,001 and up" read better as "above 272,000".
        if (state) cliffs.push({ kind: "size", state, at: low % 1000 === 1 ? low - 1 : low, ...factors });
      } else if (conditions.effective_from) {
        const days = daysBetween(today, conditions.effective_from);
        if (days > 0 && days <= CLIFF_DAYS) cliffs.push({ kind: "date", from: conditions.effective_from, days, ...factors });
      } else if (conditions.window) {
        cliffs.push({ kind: "peak", window: conditions.window, ...factors });
      }
    }
    return cliffs;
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
    let ranked = rank(models, wanted, constraints);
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
    for (const entry of ranked) entry.cost = estimateCost(entry.model, load, today);
    const cap = (constraints || {}).max_monthly_usd;
    if (cap != null) {
      // A model with no price on record cannot be shown to fit a budget.
      const within = ranked.filter((entry) => usd(entry) != null && usd(entry) <= cap);
      if (within.length < ranked.length) result.reasons.push({ code: "over_budget", count: ranked.length - within.length, cap });
      ranked = within;
      result.considered = ranked.length;
      if (!ranked.length) {
        result.reasons.push({ code: "no_candidates" });
        return result;
      }
    }
    const [ordered, lower] = order(ranked, wanted, priority, result);
    const pick = ordered[0];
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

  // Apply the priority rule to priced entries. Returns the models with the best
  // coverage in the order the rule gives, and the models with less coverage behind
  // them. Writes `coverage` and `reasons` on the result.
  function order(entries, wanted, priority, result) {
    const top = Math.max(...entries.map((entry) => entry.matched.length));
    const pool = entries.filter((entry) => entry.matched.length === top).sort(byQuality);
    result.coverage = !wanted.length ? "unrequested" : top === 0 ? "none" : top === wanted.length ? "full" : "partial";
    if (result.coverage === "partial") result.reasons.push({ code: "partial_coverage", matched: top, wanted: wanted.length });
    else if (result.coverage === "none") result.reasons.push({ code: "no_evidence" });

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
      // Balanced: the cheapest of the top third (at least two) by evidence and index.
      const size = Math.max(MIN_TIER, Math.ceil(measured.length / 3));
      const tier = measured.slice(0, size).sort(cheapestFirst);
      ordered = tier.concat(pool.filter((entry) => !tier.includes(entry)));
      result.reasons.push({ code: usd(tier[0]) != null ? "cheapest_in_top_tier" : "top_tier", tier: size, measured: measured.length });
    } else {
      ordered = tied.slice().sort(cheapestFirst).concat(pool.filter((entry) => !tied.includes(entry)));
      result.reasons.push({ code: usd(ordered[0]) != null ? "cheapest_among_strongest" : "strongest_evidence" });
    }
    const unpriced = pool.length - priced.length;
    if (unpriced && priority !== "quality") result.reasons.push({ code: "unpriced_skipped", count: unpriced });
    const lower = entries.filter((entry) => entry.matched.length < top).sort(byQuality);
    return [ordered, lower];
  }

  // Order the caller's own models: which to use first, which to fall back to.
  // Never looks outside the list and never drops a usable model. See engine.py.
  function route(models, candidates, wanted, today, priority, constraints, workload, diversify) {
    priority = PRIORITIES.includes(priority) ? priority : "balanced";
    constraints = constraints || {};
    const load = workload || REFERENCE_WORKLOAD;
    const result = {
      priority,
      wanted,
      workload: load,
      workload_is_reference: !workload,
      primary: null,
      fallbacks: [],
      excluded: [],
      coverage: "none",
      reasons: [],
      warnings: [],
      suggestion: null,
    };
    const current = [];
    const leaving = [];
    const seen = new Set();
    for (const identifier of candidates) {
      const model = resolve(models, identifier);
      if (!model) {
        result.excluded.push({ query: identifier, reason: "unknown" });
        continue;
      }
      if (seen.has(model.slug)) continue;
      seen.add(model.slug);
      if (!CALLABLE.includes(model.status)) {
        result.excluded.push({ query: identifier, reason: "retired", model: brief(model), replaced_by: model.replaced_by ?? null });
        continue;
      }
      const failed = unmet(model, constraints);
      if (failed.length) {
        result.excluded.push({ query: identifier, reason: "constraint", model: brief(model), unmet: failed });
        continue;
      }
      const matched = match(model, wanted);
      const entry = { model, matched, weight: weightOf(matched), cost: estimateCost(model, load, today), query: identifier };
      const cap = constraints.max_monthly_usd;
      if (cap != null && (usd(entry) == null || usd(entry) > cap)) {
        result.excluded.push({ query: identifier, reason: "constraint", model: brief(model), unmet: ["max_monthly_usd"] });
        continue;
      }
      (SUGGESTABLE.includes(model.status) ? current : leaving).push(entry);
    }

    let chain = [];
    if (current.length) {
      const [ordered, lower] = order(current, wanted, priority, result);
      chain = ordered.concat(lower);
      if (diversify !== false) chain = alternateProviders(chain);
    } else if (leaving.length) {
      result.reasons.push({ code: "only_deprecated" });
    }
    chain = chain.concat(leaving.sort(byQuality));
    if (!chain.length) {
      result.reasons = [{ code: "no_candidates" }];
      return result;
    }

    const steps = chain.map((entry, position) => {
      const model = entry.model;
      const flags = [];
      if (wanted.length && !entry.matched.length) flags.push("no_evidence");
      if (!SUGGESTABLE.includes(model.status)) flags.push("deprecated");
      else if (model.fresh === "stale") flags.push("unverified");
      if (position && chain[position - 1].model.provider === model.provider) flags.push("same_provider");
      return { ...toEntry(entry), query: entry.query, flags, retires: model.retires ?? null };
    });
    result.primary = steps[0];
    result.fallbacks = steps.slice(1);

    const providers = new Set(chain.map((entry) => entry.model.provider));
    if (chain.length === 1) result.warnings.push({ code: "no_fallback" });
    else if (providers.size === 1) result.warnings.push({ code: "single_provider" });
    if (providers.size === 1) {
      // Name the best model from another provider, so the gap is actionable.
      const others = models.filter((item) => providers.has(item.provider)).map((item) => item.slug);
      const outside = decide(models, wanted, today, priority, { ...constraints, exclude: others, only: null }, workload);
      result.suggestion = outside.pick;
    }
    return result;
  }

  // Keep the order, but make each step change provider while another one is left.
  function alternateProviders(chain) {
    const result = chain.slice(0, 1);
    let rest = chain.slice(1);
    while (rest.length) {
      const last = result[result.length - 1].model.provider;
      const following = rest.find((entry) => entry.model.provider !== last) || rest[0];
      result.push(following);
      rest = rest.filter((entry) => entry !== following);
    }
    return result;
  }

  // Catalog slugs for the ids that resolve; unknown ids are skipped.
  function resolveSlugs(models, identifiers) {
    const slugs = identifiers.map((identifier) => resolve(models, identifier)).filter(Boolean).map((model) => model.slug);
    return [...new Set(slugs)];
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
    // A record whose status nobody has confirmed reads as unverified, not as missing.
    else if (status === "unknown") verdict = "unverified";
    const replacement = model.replaced_by ? resolve(models, model.replaced_by) : null;
    let dimensions = model.strengths.filter((claim) => claim.basis !== "rule_derived").map((claim) => claim.dimension);
    if (!dimensions.length) dimensions = model.strengths.map((claim) => claim.dimension);
    dimensions = [...new Set(dimensions)];
    const alternatives =
      verdict !== "current" ? decide(models, dimensions, today, "balanced", { exclude: [model.slug] }) : null;
    // What moving costs: to the provider's named replacement; when the catalog does not
    // hold it, to the same provider's current model for the same strengths (the move most
    // teams make); failing that, to the pick from the whole catalog.
    let target = replacement;
    let basis = "official";
    if (!target && alternatives) {
      const near = decide(models, dimensions, today, "balanced", { exclude: [model.slug], provider: model.provider });
      for (const [found, name] of [[near, "same_provider"], [alternatives, "catalog"]]) {
        if (found.pick) {
          target = resolve(models, found.pick.slug);
          basis = name;
          break;
        }
      }
    }
    const lowered = String(identifier).toLowerCase();
    const exact = model.call.find((item) => item.id.toLowerCase() === lowered);
    // How the string was recognised: an API id on record, an alias the provider can
    // repoint, or only the model's name.
    const matchedBy = exact && exact.id_type === "alias" ? "alias" : exact || lowered === model.slug ? "id" : "name";
    return {
      query: identifier,
      found: true,
      matched_by: matchedBy,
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
      migration: verdict !== "current" && target ? migration(model, target, today, basis) : null,
    };
  }

  // What changes when moving from one model to another: price, limits, abilities.
  // `basis` says why this target: "official" (the replacement the provider names),
  // "same_provider" (the provider's current model for the same strengths) or "catalog".
  function migration(source, target, today, basis, workload) {
    const load = workload || REFERENCE_WORKLOAD;
    const firstTier = (model) => {
      const price = model.price;
      if (!price || !price.tiers.length) return null;
      const tier = price.tiers[0];
      return { currency: price.currency, input: tier.input, output: tier.output };
    };
    const ratio = (after, before) => (after && before ? Math.round((after / before) * 100) / 100 : null);
    const before = firstTier(source);
    const after = firstTier(target);
    const oldCost = estimateCost(source, load, today);
    const newCost = estimateCost(target, load, today);
    const oldClaims = bestClaims(source);
    const newClaims = bestClaims(target);
    const oldInputs = source.inputs || [];
    const newInputs = target.inputs || [];
    return {
      from: brief(source),
      to: brief(target),
      basis: basis || "official",
      official: (basis || "official") === "official",
      // A replacement can itself be on its way out; the brief says so.
      target_status: target.status == null ? null : target.status,
      price:
        before && after
          ? {
              from: before,
              to: after,
              input_factor: ratio(toUsd(after.input, after.currency), toUsd(before.input, before.currency)),
              output_factor: ratio(toUsd(after.output, after.currency), toUsd(before.output, before.currency)),
            }
          : null,
      cost:
        oldCost && newCost
          ? { from_monthly_usd: oldCost.monthly_usd, to_monthly_usd: newCost.monthly_usd, factor: ratio(newCost.monthly_usd, oldCost.monthly_usd) }
          : null,
      context: { from: source.context ?? null, to: target.context ?? null },
      max_output: { from: source.max_output ?? null, to: target.max_output ?? null },
      index: { from: source.index ?? null, to: target.index ?? null },
      inputs_lost: oldInputs.filter((item) => !newInputs.includes(item)),
      inputs_gained: newInputs.filter((item) => !oldInputs.includes(item)),
      features_lost: source.features.filter((item) => !target.features.includes(item)),
      features_gained: target.features.filter((item) => !source.features.includes(item)),
      strengths_lost: Object.keys(oldClaims).filter((item) => !(item in newClaims)),
      strengths_gained: Object.keys(newClaims).filter((item) => !(item in oldClaims)),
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
    interpretTask,
    decide,
    route,
    planTeam,
    resolve,
    resolveSlugs,
    unmet,
    check,
    migration,
    priceCliffs,
    lifecycleCalendar,
    brief,
  };
});
