// What each command and MCP tool answers: pure functions from a catalog and plain
// arguments to a JSON-ready result. The CLI's --json output and the MCP tools both
// return these, so they cannot drift apart.
import { engine, exporters } from "./engine.mjs";
import {
  card,
  costView,
  exportRoute,
  localizeDecision,
  localizeReview,
  localizeRoute,
  localizeTeam,
  profile,
  vocabulary,
} from "./localize.mjs";
import { MESSAGES } from "./messages.mjs";
import { savings, SavingsError } from "./savings.mjs";

/** A mistake in the caller's input, reported back instead of thrown as a crash. */
export class ToolError extends Error {}

const langOf = (args) => (MESSAGES[args.lang] ? args.lang : "en");

function strengthsOf(context, args) {
  const known = context.catalog.dimensions.map((item) => item.id);
  const given = args.strengths || [];
  const unknown = given.filter((id) => !known.includes(id));
  if (unknown.length) {
    throw new ToolError(MESSAGES[langOf(args)].unknownStrength(unknown.join(", "), known.join(", ")));
  }
  return given;
}

/**
 * Map free text to strength ids with the catalog's keyword table. A catalog saved
 * before the table existed leaves the text uninterpreted.
 */
export function interpretTask(context, task) {
  const { catalog } = context;
  if (!task || !catalog.task_keywords) return [];
  const known = new Set(catalog.dimensions.map((item) => item.id));
  return engine.interpretTask(task, catalog.task_keywords).filter((id) => known.has(id));
}

/** Strengths asked for by id plus those read from the task text, and a note when the text added nothing. */
function wantedOf(context, args) {
  const interpreted = interpretTask(context, args.task);
  const wanted = [...new Set([...strengthsOf(context, args), ...interpreted])];
  const head = { interpreted_from_task: interpreted };
  if (args.task && !interpreted.length) head.note = MESSAGES[langOf(args)].taskIgnored;
  return { wanted, head };
}

function workloadOf(args) {
  if (args.input_tokens == null && args.output_tokens == null && args.requests_per_month == null) return null;
  const reference = engine.REFERENCE_WORKLOAD;
  return {
    input_tokens: args.input_tokens ?? reference.input_tokens,
    output_tokens: args.output_tokens ?? reference.output_tokens,
    requests: args.requests_per_month || reference.requests,
    cached_fraction: 0,
  };
}

export function decideModel(context, args = {}) {
  const { catalog } = context;
  const { wanted, head } = wantedOf(context, args);
  const decision = engine.decide(
    catalog.models,
    wanted,
    catalog.today,
    args.priority || "balanced",
    {
      provider: args.provider ?? null,
      min_context: args.min_context ?? null,
      open_weights: args.open_weights ?? null,
      max_monthly_usd: args.max_monthly_usd ?? null,
    },
    workloadOf(args)
  );
  const view = localizeDecision(decision, vocabulary(catalog, langOf(args)));
  if (view.pick && context.site) view.pick.page = `${context.site}/models/${view.pick.slug}/`;
  return { ...head, ...view };
}

export function routeModels(context, args = {}) {
  const { catalog } = context;
  const { wanted, head } = wantedOf(context, args);
  const route = engine.route(
    catalog.models,
    args.models || [],
    wanted,
    catalog.today,
    args.priority || "balanced",
    {
      min_context: args.min_context ?? null,
      inputs: args.needs_image_input ? ["image"] : [],
      max_monthly_usd: args.max_monthly_usd ?? null,
    },
    workloadOf(args),
    args.diversify !== false,
    endpointsOf(args),
    observedOf(args)
  );
  const words = vocabulary(catalog, langOf(args));
  const view = { ...head, ...localizeRoute(route, words) };
  if (args.export) {
    if (!exporters.TARGETS[args.export]) {
      throw new ToolError(
        MESSAGES[words.lang].unknownExport(args.export, Object.keys(exporters.TARGETS).join(", "))
      );
    }
    view.export = exportRoute(route, args.export, words);
  }
  return view;
}

/**
 * Which address each model is called through. `endpoints` maps a label to the ids behind
 * it; a health report from `llm-hub doctor` (`health`) names the endpoint of each model
 * it tested.
 */
function endpointsOf(args) {
  const found = {};
  for (const item of args.health?.results || []) if (item.endpoint) found[item.id] = item.endpoint;
  for (const [label, ids] of Object.entries(args.endpoints || {})) for (const id of ids) found[id] = label;
  return Object.keys(found).length ? found : null;
}

/** What the caller measured: ids that did not answer, and each tested model's result. */
function observedOf(args) {
  const found = {};
  for (const item of args.health?.results || []) {
    found[item.id] = item.ok
      ? { ok: true, first_token_ms: item.first_token_ms ?? null, tools: item.tools ?? null }
      : { ok: false, error: item.error ?? null };
  }
  for (const id of args.unreachable || []) found[id] = { ok: false };
  return Object.keys(found).length ? found : null;
}

/** What needs action among the caller's own models, and what changed for them. */
export function reviewModels(context, args = {}) {
  const { catalog } = context;
  const lang = langOf(args);
  if (args.since != null && !/^\d{4}-\d{2}-\d{2}/.test(args.since)) {
    throw new ToolError(MESSAGES[lang].badDate(args.since));
  }
  const result = engine.review(catalog.models, args.models || [], catalog.today, catalog.changes || [], args.since || null);
  const view = localizeReview(result, vocabulary(catalog, lang));
  // A catalog saved before it carried its change history can say what is, not what changed.
  if (!Array.isArray(catalog.changes)) view.note = MESSAGES[lang].noHistory;
  return view;
}

/** From real usage per model: the cost at list price and what a model no weaker on record would cost. */
export function estimateSavings(context, args = {}) {
  try {
    return savings(context.catalog, args.usage || [], { days: args.days || 30, strengths: args.strengths || [] });
  } catch (error) {
    if (error instanceof SavingsError) throw new ToolError(error.message);
    throw error;
  }
}

/** Recent recorded changes to the catalog, newest first; optionally for some models only. */
export function listChanges(context, args = {}) {
  const { catalog } = context;
  const lang = langOf(args);
  const since = String(args.since || "").slice(0, 10);
  const wanted = (args.models || []).map((id) => engine.resolve(catalog.models, id)?.slug).filter(Boolean);
  const events = (catalog.changes || [])
    .filter((event) => (!since || event.date >= since) && (!args.models?.length || wanted.includes(event.model.slug)))
    .slice(0, args.limit || 20);
  const view = {
    as_of: catalog.today,
    since: since || null,
    data: events.map((event) => ({
      date: event.date,
      type: event.type,
      model: event.model,
      before: event.before ?? null,
      after: event.after ?? null,
      summary: event.summary?.[lang] ?? event.summary?.en ?? event.type,
    })),
  };
  if (!Array.isArray(catalog.changes)) view.note = MESSAGES[lang].noHistory;
  return view;
}

export function planAgentTeam(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  const known = catalog.roles.map((role) => role.id);
  const asked = args.roles?.length ? args.roles : known;
  const unknown = asked.filter((id) => !known.includes(id));
  if (unknown.length) throw new ToolError(MESSAGES[words.lang].unknownRole(unknown.join(", "), known.join(", ")));
  const roles = catalog.roles.filter((role) => asked.includes(role.id));
  const pool = args.models?.length ? args.models : null;
  const plan = engine.planTeam(
    catalog.models,
    roles,
    catalog.today,
    {
      provider: args.provider ?? null,
      open_weights: args.open_weights ?? null,
      only: pool ? engine.resolveSlugs(catalog.models, pool) : null,
    },
    null,
    args.priority || null
  );
  const result = {
    // Every role is priced on the engine's reference workload.
    workload: engine.REFERENCE_WORKLOAD,
    ...localizeTeam(plan, roles, words),
  };
  if (pool) result.unresolved = pool.filter((id) => !engine.resolve(catalog.models, id));
  return result;
}

export function estimateCost(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  const wanted = strengthsOf(context, args);
  const workload = {
    input_tokens: args.input_tokens ?? 0,
    output_tokens: args.output_tokens ?? 0,
    requests: args.requests_per_month ?? 1000,
    cached_fraction: args.cached_fraction ?? 0,
  };
  if (args.models?.length) {
    const data = args.models.map((query) => {
      const model = engine.resolve(catalog.models, query);
      const cost = model ? engine.estimateCost(model, workload, catalog.today) : null;
      return {
        query,
        ...(model ? { id: model.id, name: model.name, provider: model.provider } : {}),
        cost: costView(cost, words),
      };
    });
    return { workload, data };
  }
  const table = engine.costTable(catalog.models, workload, catalog.today, wanted);
  const data = table.slice(0, args.limit ?? 15).map(({ model, cost }) => ({
    id: model.id,
    name: model.name,
    provider: model.provider,
    cost: costView(cost, words),
  }));
  return { workload, total: table.length, data };
}

export function checkModel(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  const { query, found, verdict, alternatives, migration, ...facts } = engine.check(
    catalog.models,
    args.model,
    catalog.today
  );
  const view = { query, found, verdict, message: words.verdict(verdict), ...facts };
  // What the move changes: price, limits and abilities, as numbers and as sentences.
  if (migration) view.migration = { ...migration, brief: words.migration(migration) };
  if (found) {
    const note = words.matched({ query, ...facts });
    if (note) view.match_note = note;
    // The provider's own deprecation page, for what the brief does not cover.
    const notice = verdict !== "current" && catalog.lifecycle_sources?.[facts.model.provider];
    if (notice) view.notice = notice;
  }
  if (alternatives) {
    // What to use instead: the pick and why, without the full decision around it.
    const { rule, coverage, pick, explanation, fallbacks } = localizeDecision(alternatives, words);
    view.alternatives = { rule, coverage, pick, explanation, fallbacks };
  }
  return view;
}

export function listLifecycle(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  const data = engine.lifecycleCalendar(catalog.models, catalog.today).map((row) => ({
    id: row.model.id,
    name: row.model.name,
    provider: row.model.provider,
    status: row.status,
    deprecated: row.deprecated,
    retires: row.retires,
    days_left: row.days_left,
    replaced_by: row.replaced_by,
  }));
  const statuses = [...new Set(data.map((row) => row.status))];
  return {
    today: catalog.today,
    meaning: Object.fromEntries(statuses.map((status) => [status, words.verdict(status)])),
    data,
  };
}

export function getModel(context, args = {}) {
  const { catalog } = context;
  const model = engine.resolve(catalog.models, args.model ?? "");
  if (!model) throw new ToolError(MESSAGES[langOf(args)].noModel(args.model));
  return profile(model, vocabulary(catalog, langOf(args)), context.site);
}

export function searchModels(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  if (args.strength) strengthsOf(context, { ...args, strengths: [args.strength] });
  const query = (args.query || "").trim().toLowerCase();
  // The catalog lists models most recently released or verified first.
  const found = catalog.models.filter(
    (model) =>
      (!query ||
        model.name.toLowerCase().includes(query) ||
        model.slug.includes(query) ||
        model.call.some((item) => item.id.toLowerCase().includes(query))) &&
      (!args.provider || model.provider === args.provider) &&
      (!args.strength || model.strengths.some((claim) => claim.dimension === args.strength)) &&
      (args.include_stale !== false || !model.archived)
  );
  return { total: found.length, data: found.slice(0, args.limit ?? 10).map((model) => card(model, words)) };
}

export function listStrengths(context, args = {}) {
  const { catalog } = context;
  const words = vocabulary(catalog, langOf(args));
  const counts = {};
  for (const model of catalog.models) {
    for (const id of new Set(model.strengths.map((claim) => claim.dimension))) counts[id] = (counts[id] || 0) + 1;
  }
  return {
    bases: (catalog.bases || []).map((item) => ({ id: item.id, label: words.text(item.label), weight: item.weight })),
    priorities: (catalog.priorities || []).map((item) => ({
      id: item.id,
      label: words.text(item.label),
      rule: words.text(item.rule),
    })),
    dimensions: catalog.dimensions.map((item) => ({
      id: item.id,
      group: item.group,
      label: words.text(item.label),
      description: words.text(item.description),
      model_count: counts[item.id] || 0,
    })),
    roles: (catalog.roles || []).map((item) => ({
      id: item.id,
      label: words.text(item.label),
      strengths: item.strengths,
      priority: item.priority,
    })),
    benchmarks: (catalog.benchmarks || []).map((item) => ({
      id: item.id,
      name: item.name,
      dimension: item.dimension,
      publisher: item.publisher,
      url: item.url,
    })),
  };
}
