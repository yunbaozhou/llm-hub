// llm-hub savings: from what you actually used, what the same work would cost on a model
// that is no weaker by the evidence on record. Computed on this machine from your usage
// export; nothing about your usage is sent anywhere.
//
// "No weaker" is a statement about evidence, not about your task: the candidate takes the
// same kinds of input, scores at least as high on the independent index and, when you name
// the strengths the work needs, has evidence at least as strong for each. Whether it does
// your work as well is for you to test before switching.
import { engine } from "./engine.mjs";

export class SavingsError extends Error {}

/** Share of the bill a switch must save to be worth naming. */
export const WORTHWHILE = 0.1;
const COLUMNS = {
  model: ["model", "model_id", "model_name", "model_permaslug", "deployment", "模型"],
  input: ["input_tokens", "prompt_tokens", "tokens_prompt", "input", "prompt"],
  output: ["output_tokens", "completion_tokens", "tokens_completion", "output", "completion"],
  cached: ["cached_tokens", "cached_input_tokens", "cache_read_input_tokens", "tokens_cached", "cached"],
  requests: ["requests", "request_count", "num_requests", "count", "calls"],
  cost: ["cost", "cost_usd", "total_cost", "spend", "usd"],
};

/** A small CSV reader: quoted fields, doubled quotes, commas and line breaks inside quotes. */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  const source = text.replace(/^\uFEFF/, "");
  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    if (quoted) {
      if (char === '"' && source[index + 1] === '"') { field += '"'; index += 1; }
      else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"') quoted = true;
    else if (char === ",") { row.push(field); field = ""; }
    else if (char === "\n" || char === "\r") {
      if (char === "\r" && source[index + 1] === "\n") index += 1;
      row.push(field);
      if (row.some((value) => value !== "")) rows.push(row);
      row = [];
      field = "";
    } else field += char;
  }
  row.push(field);
  if (row.some((value) => value !== "")) rows.push(row);
  return rows;
}

/** Records from a usage export: CSV with a header row, a JSON array, or JSON lines. */
export function readUsage(text) {
  const trimmed = text.trim();
  let records;
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed);
      records = Array.isArray(parsed) ? parsed : parsed.data || parsed.rows || parsed.usage || [parsed];
    } catch {
      try {
        records = trimmed.split(/\r?\n/).filter(Boolean).map((line) => JSON.parse(line));
      } catch (error) {
        throw new SavingsError(`The usage file is neither CSV nor JSON: ${error.message}`);
      }
    }
  } else {
    const [header, ...rows] = parseCsv(text);
    if (!header) throw new SavingsError("The usage file is empty.");
    records = rows.map((row) => Object.fromEntries(header.map((name, place) => [name, row[place] ?? ""])));
  }
  if (!Array.isArray(records) || !records.length) throw new SavingsError("The usage file holds no rows.");
  return records;
}

/** Totals per model. Column names are matched loosely; `columns` overrides the guess. */
export function aggregate(records, columns = {}) {
  const names = Object.keys(records[0] || {});
  const find = (kind) => {
    if (columns[kind]) {
      if (!names.includes(columns[kind])) throw new SavingsError(`There is no column named "${columns[kind]}". Columns: ${names.join(", ")}.`);
      return columns[kind];
    }
    const lower = new Map(names.map((name) => [name.trim().toLowerCase(), name]));
    return COLUMNS[kind].map((candidate) => lower.get(candidate)).find(Boolean) || null;
  };
  const column = Object.fromEntries(Object.keys(COLUMNS).map((kind) => [kind, find(kind)]));
  for (const kind of ["model", "input", "output"]) {
    if (!column[kind]) {
      throw new SavingsError(
        `Could not find the ${kind} column (looked for: ${COLUMNS[kind].join(", ")}). Columns in the file: ${names.join(", ")}. Name it with --${kind}-column.`
      );
    }
  }
  const number = (value) => {
    const parsed = Number(String(value ?? "").replace(/[, ]/g, ""));
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  };
  const totals = new Map();
  for (const record of records) {
    const id = String(record[column.model] ?? "").trim();
    if (!id) continue;
    const entry = totals.get(id) || { model: id, input_tokens: 0, output_tokens: 0, cached_tokens: 0, requests: 0, cost_usd: 0 };
    entry.input_tokens += number(record[column.input]);
    entry.output_tokens += number(record[column.output]);
    entry.cached_tokens += column.cached ? number(record[column.cached]) : 0;
    entry.requests += column.requests ? number(record[column.requests]) : 1;
    entry.cost_usd += column.cost ? number(record[column.cost]) : 0;
    totals.set(id, entry);
  }
  return { usage: [...totals.values()], columns: column, has_cost: Boolean(column.cost) };
}

const round = (value) => Number(value.toFixed(2));

/**
 * For each model used: its monthly cost at list price, and the cheapest model that is no
 * weaker by the evidence on record, when that saves at least a tenth.
 *
 * usage: [{ model, input_tokens, output_tokens, cached_tokens?, requests }] for `days` days.
 */
export function savings(catalog, usage, options = {}) {
  const { days = 30, strengths = [] } = options;
  if (!(days > 0)) throw new SavingsError("--days must be a positive number of days.");
  const known = catalog.dimensions.map((item) => item.id);
  const unknown = strengths.filter((id) => !known.includes(id));
  if (unknown.length) throw new SavingsError(`Unsupported strength: ${unknown.join(", ")}. Known strengths: ${known.join(", ")}.`);
  const scale = 30 / days;
  const { models, today } = catalog;
  const rows = [];
  for (const used of usage) {
    const requests = Math.max(used.requests || 0, 1);
    const workload = {
      input_tokens: used.input_tokens / requests,
      output_tokens: used.output_tokens / requests,
      requests: requests * scale,
      cached_fraction: used.input_tokens > 0 ? Math.min((used.cached_tokens || 0) / used.input_tokens, 1) : 0,
    };
    const row = { query: used.model, requests_per_month: Math.round(workload.requests), workload, found: false, monthly_usd: null, alternative: null };
    if (used.cost_usd) row.billed_usd_per_month = round(used.cost_usd * scale);
    const model = engine.resolve(models, used.model);
    if (!model) { rows.push({ ...row, reason: "unknown" }); continue; }
    const cost = engine.estimateCost(model, workload, today);
    Object.assign(row, { found: true, model: { id: model.id, slug: model.slug, name: model.name, provider_name: model.provider_name }, index: model.index ?? null });
    if (!cost) { rows.push({ ...row, reason: "unpriced" }); continue; }
    row.monthly_usd = round(cost.monthly_usd);
    if (model.index == null) { rows.push({ ...row, reason: "unmeasured" }); continue; }

    // The candidate must take every kind of input this model takes, hold a request of this
    // size with room to spare, score at least as high on the index, and have evidence at
    // least as strong for each strength the work needs.
    const mine = Object.fromEntries(engine.match(model, strengths).map((claim) => [claim.dimension, engine.BASIS_WEIGHT[claim.basis] || 0]));
    const size = workload.input_tokens + workload.output_tokens;
    let best = null;
    for (const other of models) {
      if (other.slug === model.slug || !["active", "preview"].includes(other.status) || other.fresh === "stale") continue;
      if (other.index == null || other.index < model.index) continue;
      if (!(model.inputs || []).every((kind) => (other.inputs || []).includes(kind))) continue;
      if (other.context != null && other.context < size * 2) continue;
      const theirs = Object.fromEntries(engine.match(other, strengths).map((claim) => [claim.dimension, engine.BASIS_WEIGHT[claim.basis] || 0]));
      if (!strengths.every((id) => (theirs[id] || 0) >= (mine[id] || 0) && (theirs[id] || 0) > 0)) continue;
      const price = engine.estimateCost(other, workload, today);
      if (!price) continue;
      if (!best || price.monthly_usd < best.usd || (price.monthly_usd === best.usd && other.slug < best.model.slug)) best = { model: other, usd: price.monthly_usd };
    }
    if (best && best.usd <= cost.monthly_usd * (1 - WORTHWHILE)) {
      row.alternative = {
        id: best.model.id,
        slug: best.model.slug,
        name: best.model.name,
        provider_name: best.model.provider_name,
        index: best.model.index,
        monthly_usd: round(best.usd),
        saving_usd: round(cost.monthly_usd - best.usd),
        saving_percent: Math.floor((1 - best.usd / cost.monthly_usd) * 100),
      };
    } else row.reason = "already_cheapest";
    rows.push(row);
  }
  rows.sort((a, b) => (b.alternative?.saving_usd || 0) - (a.alternative?.saving_usd || 0) || (b.monthly_usd || 0) - (a.monthly_usd || 0));
  const priced = rows.filter((row) => row.monthly_usd != null);
  const now = priced.reduce((sum, row) => sum + row.monthly_usd, 0);
  const saved = rows.reduce((sum, row) => sum + (row.alternative?.saving_usd || 0), 0);
  return {
    as_of: today,
    days,
    strengths,
    rule: "same_inputs_index_not_lower_evidence_not_weaker",
    rows,
    totals: { monthly_usd: round(now), after_usd: round(now - saved), saving_usd: round(saved), saving_percent: now > 0 ? Math.floor((saved / now) * 100) : 0 },
    not_priced: rows.filter((row) => row.monthly_usd == null).map((row) => row.query),
  };
}

const usd = (value) => `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const TEXT = {
  en: {
    head: (result) => `At list prices your usage costs about ${usd(result.totals.monthly_usd)} a month.`,
    total: (result) =>
      result.totals.saving_usd > 0
        ? `Switching where a model that is no weaker on record is cheaper: about ${usd(result.totals.after_usd)} a month, ${usd(result.totals.saving_usd)} less (${result.totals.saving_percent}%).`
        : "No model that is no weaker on record is at least 10% cheaper for this usage.",
    line: (row) => `${row.query} → ${row.model.name}: ${usd(row.monthly_usd)} / month`,
    swap: (alt, row) => `    could be ${alt.name} (${alt.id}): ${usd(alt.monthly_usd)} / month, ${alt.saving_percent}% less; index ${alt.index} against ${row.index}`,
    reasons: {
      already_cheapest: "    nothing at least as strong on record is 10% cheaper",
      unmeasured: "    no independent index on record, so nothing is compared with it",
      unpriced: "no price on record",
      unknown: "not in the catalog",
    },
    billed: (value) => `    your file says you were billed about ${usd(value)} / month`,
    rule: (result) =>
      `Rule: the candidate takes the same kinds of input, scores at least as high on the independent index${result.strengths.length ? `, and has evidence at least as strong for ${result.strengths.join(", ")}` : ""}.`,
    caveat: "This compares evidence and list prices. It does not show the candidate does your work as well: test it on your own cases before switching.",
  },
  zh: {
    head: (result) => `按公开价格，你的用量每月约 ${usd(result.totals.monthly_usd)}。`,
    total: (result) =>
      result.totals.saving_usd > 0
        ? `把能换的换成有同等依据、更便宜的模型：每月约 ${usd(result.totals.after_usd)}，少 ${usd(result.totals.saving_usd)}（${result.totals.saving_percent}%）。`
        : "按这份用量，没有哪个有同等依据的模型能便宜 10% 以上。",
    line: (row) => `${row.query} → ${row.model.name}：${usd(row.monthly_usd)} / 月`,
    swap: (alt, row) => `    可以换成 ${alt.name}（${alt.id}）：${usd(alt.monthly_usd)} / 月，少 ${alt.saving_percent}%；独立能力指数 ${alt.index}，现在的是 ${row.index}`,
    reasons: {
      already_cheapest: "    有同等依据的模型里，没有便宜 10% 以上的",
      unmeasured: "    没有独立能力指数，无从比较",
      unpriced: "价格未收录",
      unknown: "目录里没有",
    },
    billed: (value) => `    你的文件里实际计费约 ${usd(value)} / 月`,
    rule: (result) => `规则：候选模型支持同样的输入类型，独立能力指数不低于现在的${result.strengths.length ? `，并且在 ${result.strengths.join("、")} 上的依据不弱于现在的` : ""}。`,
    caveat: "这里比较的是依据和公开价格，不能说明候选模型在你的任务上做得一样好：切换前请用自己的样例验证。",
  },
};

export function renderSavings(result, lang = "en") {
  const say = TEXT[lang] || TEXT.en;
  const lines = [say.head(result), say.total(result), ""];
  for (const row of result.rows) {
    if (!row.found || row.monthly_usd == null) {
      lines.push(`${row.query}: ${say.reasons[row.reason]}`);
      continue;
    }
    lines.push(say.line(row));
    if (row.alternative) lines.push(say.swap(row.alternative, row));
    else if (row.reason) lines.push(say.reasons[row.reason]);
    if (row.billed_usd_per_month) lines.push(say.billed(row.billed_usd_per_month));
  }
  lines.push("", say.rule(result), say.caveat);
  return lines.join("\n");
}
