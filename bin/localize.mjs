// Readable, single-language views of engine results, built from the catalog's own
// texts. They follow localize_decision / localize_route in llm_hub/catalog/intel.py,
// trimmed so that payloads sent to an agent stay small: the chosen model carries
// its evidence in full, the models around it carry only what tells them apart.

import { briefs, exporters } from "./engine.mjs";

const fill = (template, values) =>
  template.replace(/\{(\w+)\}/g, (whole, key) => (values[key] == null ? whole : String(values[key])));

const round = (value) => (value == null ? null : Number(value.toPrecision(6)));
// How many of the ordered candidates a decision lists.
const RANKING = 5;

/** Lookups into the catalog's vocabulary for one language; unknown codes fall back to the code. */
export function vocabulary(catalog, lang = "en") {
  const texts = catalog.texts || {};
  const say = (group, code) => group?.[code]?.[lang] ?? group?.[code]?.en ?? code;
  const text = (value) => value?.[lang] ?? value?.en ?? null;
  const byId = (list) => Object.fromEntries((list || []).map((item) => [item.id, item]));
  const dimensions = byId(catalog.dimensions);
  const priorities = byId(catalog.priorities);
  const bases = byId(catalog.bases);
  const route = texts.route || {};
  return {
    lang,
    text,
    dimension: (id) => text(dimensions[id]?.label) ?? id,
    basis: (id) => text(bases[id]?.label) ?? id,
    rule: (priority) => text(priorities[priority]?.rule) ?? priority,
    reasons: (list) => list.map((reason) => fill(say(texts.reasons, reason.code), reason)),
    costNote: (code) => say(texts.cost_notes, code),
    // Said when a checked string is an alias or was matched by name only.
    matched: (result) =>
      texts.matched?.[result.matched_by]
        ? fill(say(texts.matched, result.matched_by), { query: result.query, ...result.model })
        : null,
    // Price steps this workload sits on or near; empty when the catalog predates them.
    cliffs: (cliffs) => (texts.cliffs && cliffs?.length ? briefs.cliffMessages(cliffs, texts, lang) : []),
    // What moving to another model changes, as lines {code, tone, text}.
    migration: (migration) =>
      texts.migration && migration
        ? briefs.migrationLines(
            migration,
            texts,
            Object.fromEntries(Object.entries(dimensions).map(([id, item]) => [id, item.label])),
            lang
          )
        : [],
    verdict: (code) => say(texts.verdicts, code),
    flag: (code) => say(route.flags, code),
    // A catalog saved before these sentences existed answers with the bare code.
    warning: (item) => (route.warnings?.[item.code] ? briefs.routeWarning(item, texts, lang) : item.code),
    excluded: (item) => (route.excluded?.[item.reason] ? briefs.routeExcluded(item, texts, lang) : item.reason),
    // Why a step stands where it does: its place by the rule alone and what moved it.
    placement: (step) => (route.why && step.why ? briefs.routeWhy(step, texts, lang) : []),
    priority: (id) => text(priorities[id]?.label) ?? id,
    // What needs action among the caller's own models; null when the catalog has no texts for it.
    review: (result) => (texts.review ? briefs.reviewLines(result, texts, lang) : null),
  };
}

export function costView(cost, words) {
  if (!cost) return null;
  return {
    currency: cost.currency,
    tier: cost.tier,
    per_request: round(cost.per_request),
    monthly: round(cost.monthly),
    monthly_usd: round(cost.monthly_usd),
    notes: cost.notes.map(words.costNote),
    warnings: words.cliffs(cost.cliffs),
  };
}

function claimView(claim, words) {
  return {
    dimension: claim.dimension,
    label: words.dimension(claim.dimension),
    basis: claim.basis,
    summary: words.text(claim.summary),
    evidence_url: claim.evidence_url,
    source_name: claim.source_name,
  };
}

const identity = (item) => ({
  id: item.id,
  slug: item.slug,
  name: item.name,
  provider: item.provider,
  provider_name: item.provider_name,
});

/** The chosen model: evidence with summaries and sources, and the full cost. */
function chosen(item, words) {
  if (!item) return null;
  return {
    ...identity(item),
    index: item.index,
    context: item.context,
    evidence_weight: item.evidence_weight,
    matched: item.matched.map((claim) => claimView(claim, words)),
    cost: costView(item.cost, words),
  };
}

/** A model beside the chosen one: enough to compare, with a source for every claim. */
function beside(item) {
  if (!item) return null;
  return {
    ...identity(item),
    index: item.index,
    evidence_weight: item.evidence_weight,
    monthly_usd: round(item.cost?.monthly_usd),
    matched: item.matched.map(({ dimension, basis, evidence_url }) => ({ dimension, basis, evidence_url })),
  };
}

export function localizeDecision(decision, words) {
  return {
    priority: decision.priority,
    rule: words.rule(decision.priority),
    wanted: decision.wanted,
    coverage: decision.coverage,
    considered: decision.considered,
    pick: chosen(decision.pick, words),
    explanation: words.reasons(decision.reasons),
    reasons: decision.reasons,
    alternatives: Object.fromEntries(Object.entries(decision.alternatives).map(([kind, item]) => [kind, beside(item)])),
    fallbacks: decision.fallbacks.map(beside),
    ranking: decision.ranking.slice(0, RANKING).map((item) => ({
      id: item.id,
      name: item.name,
      provider: item.provider,
      evidence_weight: item.evidence_weight,
      index: item.index,
      monthly_usd: round(item.cost?.monthly_usd),
    })),
    workload: decision.workload,
    workload_is_reference: decision.workload_is_reference,
  };
}

export function localizeRoute(route, words) {
  const position = (item) => ({
    query: item.query,
    flags: item.flags,
    notes: item.flags.map(words.flag),
    retires: item.retires,
    endpoint: item.endpoint ?? null,
    observed: item.observed ?? null,
    // The place the rule alone gives it, and why it stands where it does.
    rank: item.rank,
    placement: words.placement(item),
  });
  const { primary, suggestion } = route;
  return {
    priority: route.priority,
    rule: words.rule(route.priority),
    wanted: route.wanted,
    coverage: route.coverage,
    primary: primary ? { ...chosen(primary, words), ...position(primary) } : null,
    fallbacks: route.fallbacks.map((item) => ({ ...beside(item), ...position(item) })),
    explanation: words.reasons(route.reasons),
    reasons: route.reasons,
    excluded: route.excluded.map((item) => ({ ...item, message: words.excluded(item) })),
    warnings: route.warnings.map((item) => ({ ...item, message: words.warning(item) })),
    // The same models under each priority, as the caller's own ids.
    orders: route.orders,
    suggestion: suggestion ? identity(suggestion) : null,
    // The caller's own spelling of each id, ready to paste into a gateway or router.
    routing: primary
      ? { source: "LLM Hub", primary: primary.query, fallbacks: route.fallbacks.map((item) => item.query) }
      : null,
    workload: route.workload,
    workload_is_reference: route.workload_is_reference,
  };
}

/** A role -> model map with fallbacks, in a shape agent frameworks can load. */
function routingTable(plan) {
  const routes = {};
  for (const { role, decision } of plan) {
    if (!decision.pick) continue;
    routes[role] = {
      model: decision.pick.id,
      provider: decision.pick.provider,
      fallbacks: decision.fallbacks.map((item) => ({ model: item.id, provider: item.provider })),
    };
  }
  return { source: "LLM Hub", routes };
}

/** One short entry per role; each priority's rule is stated once and fallbacks live in `routing`. */
export function localizeTeam(plan, roles, words) {
  const priorities = [...new Set(plan.map(({ decision }) => decision.priority))];
  return {
    rules: Object.fromEntries(priorities.map((priority) => [priority, words.rule(priority)])),
    roles: plan.map(({ role, decision }, position) => ({
      role,
      label: words.text(roles[position].label),
      strengths: decision.wanted,
      priority: decision.priority,
      coverage: decision.coverage,
      pick: beside(decision.pick),
      explanation: words.reasons(decision.reasons),
    })),
    routing: routingTable(plan),
  };
}

/** One model's full record in one language. */
export function profile(model, words, site) {
  return {
    ...identity(model),
    family: model.family,
    summary: words.text(model.summary),
    status: model.status,
    deprecated: model.deprecated,
    retires: model.retires,
    replaced_by: model.replaced_by,
    fresh: model.fresh,
    verified: model.verified,
    released: model.released,
    context: model.context,
    max_output: model.max_output,
    inputs: model.inputs,
    features: model.features,
    capabilities: model.capabilities,
    weights: model.weights,
    license: model.license,
    index: model.index,
    price: model.price,
    strengths: model.strengths.map((claim) => claimView(claim, words)),
    benchmarks: model.benchmarks,
    call: (model.call || []).map(({ channel, id, id_type }) => ({ channel, id, id_type })),
    ...(site ? { page: `${site}/models/${model.slug}/` } : {}),
  };
}

/** A compact summary used in search results. */
export function card(model, words) {
  const tier = model.price?.tiers?.[0];
  return {
    id: model.id,
    slug: model.slug,
    name: model.name,
    provider: model.provider,
    status: model.status,
    summary: words.text(model.summary),
    released: model.released,
    context: model.context,
    index: model.index,
    strengths: [...new Set(model.strengths.map((claim) => claim.dimension))],
    price: tier ? { currency: model.price.currency, input: tier.input, output: tier.output } : null,
    ...(model.retires ? { retires: model.retires, replaced_by: model.replaced_by } : {}),
  };
}

/** Gateway or SDK configuration for a route, with its notes in one language; null when nothing is usable. */
/** engine.review with a sentence for every finding. */
export function localizeReview(review, words) {
  const brief = words.review(review);
  if (!brief) return review;
  return {
    ...review,
    headline: brief.headline,
    items: review.items.map((item, place) => ({
      ...item,
      findings: item.findings.map((finding, index) => ({ ...finding, message: brief.items[place].lines[index].text })),
    })),
    new_models: review.new_models.map((entry, place) => ({ ...entry, message: brief.new_models[place] })),
  };
}

export function exportRoute(route, target, words) {
  const steps = [route.primary, ...route.fallbacks].filter(Boolean);
  if (!steps.length) return null;
  const result = exporters.exportRoute(steps, target);
  return { ...result, notes: result.notes.map((note) => note[words.lang] ?? note.en) };
}
