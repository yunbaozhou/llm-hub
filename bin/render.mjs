// Plain-text output for the terminal, written from the same results --json prints.
import { MESSAGES } from "./messages.mjs";

const SYMBOL = { USD: "$", CNY: "¥", EUR: "€" };

function money(value, currency = "USD") {
  const symbol = SYMBOL[currency] || `${currency} `;
  if (value >= 100) return symbol + Math.round(value).toLocaleString("en-US");
  if (value >= 0.01 || value === 0) return symbol + value.toFixed(2);
  return symbol + Number(value.toPrecision(2)).toString();
}

const bullets = (lines) => lines.map((line) => `  - ${line}`);
const named = (item) => `${item.name} (${item.provider_name}) · ${item.id}`;

/** Line builders that share one language's labels and punctuation. */
function writer(words) {
  const say = MESSAGES[words.lang];
  const label = (key, text) => `${say.labels[key]}${say.colon}${text}`;
  const monthly = (value) => (value == null ? say.labels.unpriced : `${money(value)} ${say.labels.perMonth}`);
  const others = (items) => items.map((item) => `${named(item)}, ${monthly(item.monthly_usd)}`).join(say.semicolon);
  // Which strengths the answer was ranked on, so text read from a task description can be checked.
  const needs = (result) =>
    result.wanted?.length ? [label("needs", result.wanted.map(words.dimension).join(say.comma))] : [];
  const why = (result) => [
    ...needs(result),
    label("rule", result.rule),
    label("why", "").trimEnd(),
    ...bullets(result.explanation),
  ];
  return { say, label, monthly, others, why };
}

function evidence(matched, words, label) {
  if (!matched.length) return [];
  return [
    label("evidence", "").trimEnd(),
    ...matched.flatMap((claim) => [
      `  - ${claim.label} [${words.basis(claim.basis)}] ${claim.summary ?? ""}`.trimEnd(),
      ...(claim.evidence_url ? [`    ${claim.evidence_url}`] : []),
    ]),
  ];
}

export function renderDecision(decision, words) {
  const { say, label, monthly, others, why } = writer(words);
  const lines = decision.note ? [decision.note] : [];
  const { pick } = decision;
  if (!pick) return [...lines, ...decision.explanation].join("\n");
  lines.push(named(pick), ...why(decision), ...evidence(pick.matched, words, label));
  if (pick.cost) {
    const scope = decision.workload_is_reference ? say.labels.reference : say.labels.yours;
    const native = pick.cost.currency === "USD" ? "" : ` (${money(pick.cost.monthly, pick.cost.currency)})`;
    const load = `${scope}${say.colon}${say.workload(decision.workload)}`;
    lines.push(label("cost", `${monthly(pick.cost.monthly_usd)}${native}${say.comma}${load}`));
    lines.push(...bullets([...pick.cost.notes, ...pick.cost.warnings]));
  } else {
    lines.push(label("cost", say.labels.unpriced));
  }
  const { cheaper, stronger } = decision.alternatives;
  if (cheaper) lines.push(label("cheaper", others([cheaper])));
  if (stronger) lines.push(label("stronger", others([stronger])));
  if (decision.fallbacks.length) lines.push(label("fallbacks", others(decision.fallbacks)));
  if (pick.page) lines.push(label("page", pick.page));
  return lines.join("\n");
}

export function renderRoute(route, words) {
  const { say, label, monthly, why } = writer(words);
  const lines = route.note ? [route.note] : [];
  const steps = route.primary ? [route.primary, ...route.fallbacks] : [];
  steps.forEach((step, position) => {
    const cost = position ? step.monthly_usd : step.cost?.monthly_usd;
    const first = position ? "" : ` [${say.labels.primary}]`;
    const through = step.endpoint ? ` @${step.endpoint}` : "";
    lines.push(`${position + 1}. ${step.query} → ${step.name} (${step.provider_name}), ${monthly(cost)}${first}${through}`);
    lines.push(...step.notes.map((note) => `     ${note}`));
    lines.push(...(step.placement || []).map((note) => `     ${note}`));
  });
  if (route.excluded.length) {
    lines.push(label("excluded", "").trimEnd());
    for (const item of route.excluded) {
      const next = item.replaced_by ? say.replacement(item.replaced_by) : "";
      lines.push(`  - ${item.query}${say.colon}${say.sentences([item.message, next])}`);
    }
  }
  if (route.warnings.length) {
    lines.push(label("warnings", "").trimEnd(), ...bullets(route.warnings.map((item) => item.message)));
  }
  if (route.suggestion && !route.warnings.some((item) => item.code === "single_endpoint")) {
    lines.push(say.suggestion(route.suggestion.name, route.suggestion.id));
  }
  lines.push(...(steps.length ? why(route) : route.explanation));
  if (steps.length > 1 && route.orders) {
    lines.push(label("orders", "").trimEnd());
    for (const [priority, order] of Object.entries(route.orders)) {
      const mark = priority === route.priority ? "*" : " ";
      lines.push(`  ${mark} ${words.priority(priority)}${say.colon}${order.join(" → ")}`);
    }
  }
  if (route.export) {
    lines.push("", label("config", route.export.title), route.export.content.trimEnd(), ...bullets(route.export.notes));
    lines.push(`  ${route.export.doc}`);
  }
  return lines.join("\n");
}

/** What needs action among the caller's own models. */
export function renderReview(review, words) {
  const say = MESSAGES[words.lang];
  const lines = [review.headline ?? "", ...(review.note ? [review.note] : [])];
  for (const item of review.items) {
    const name = item.model ? `${item.model.name} (${item.model.provider_name})` : say.labels.unknownModel;
    lines.push("", `${item.query} → ${name}`);
    if (!item.findings.length) lines.push(`  ${say.nothingToDo}`);
    for (const finding of item.findings) {
      lines.push(`  ${finding.tone === "warn" ? "!" : "-"} ${finding.message ?? finding.code}`);
    }
  }
  if (review.new_models.length) {
    lines.push("", `${say.labels.newModels}${say.colon}`.trimEnd(), ...bullets(review.new_models.map((entry) => entry.message ?? entry.model.name)));
  }
  return lines.join("\n");
}

/** Recent changes, one line each. */
export function renderChanges(result, words) {
  const say = MESSAGES[words.lang];
  const lines = result.note ? [result.note] : [];
  if (!result.data.length) lines.push(say.noChanges);
  for (const event of result.data) lines.push(`${event.date}  ${event.summary}`);
  return lines.join("\n");
}

export function renderCheck(result, words) {
  const { say, label, monthly, others } = writer(words);
  if (!result.found) return `${result.query}${say.colon}${result.message}`;
  const lines = [`${result.query} → ${result.model.name} (${result.model.provider_name})`, result.message];
  if (result.match_note) lines.push(result.match_note);
  const dates = [result.deprecated ? say.deprecatedOn(result.deprecated) : ""];
  if (result.retires) {
    dates.push(
      result.days_left > 0
        ? say.retires(result.retires, result.days_left)
        : say.retired(result.retires, -result.days_left)
    );
  } else if (result.verdict === "deprecated") {
    dates.push(say.noRetirementDate);
  }
  if (dates.some(Boolean)) lines.push(say.sentences(dates));
  if (result.replaced_by) lines.push(say.replacement(result.replaced_by, result.replacement?.name));
  const instead = result.alternatives?.pick;
  if (instead) {
    lines.push(label("instead", `${named(instead)}, ${monthly(instead.cost?.monthly_usd)}`));
    lines.push(...bullets(result.alternatives.explanation));
    if (result.alternatives.fallbacks.length) lines.push(label("fallbacks", others(result.alternatives.fallbacks)));
  }
  if (result.migration?.brief.length) {
    const mark = { warn: "!", good: "+", info: "-" };
    lines.push(label("moving", "").trimEnd());
    lines.push(...result.migration.brief.map((line) => `  ${mark[line.tone]} ${line.text}`));
  }
  if (result.notice) lines.push(label("notice", `${result.notice.name} ${result.notice.url}`));
  return lines.join("\n");
}
