/* Sentences for what the engine computes: price steps and migration briefs.
   Mirrors src/llm_hub/catalog/briefs.py; shared test cases keep them equal.
   Texts come from the catalog (catalog.texts), so every language is in one place. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.LLMHubBriefs = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const SYMBOLS = { USD: "$", CNY: "¥", EUR: "€" };

  const grouped = (whole) => String(whole).replace(/\B(?=(\d{3})+(?!\d))/g, ",");

  // A count or factor: whole numbers without a decimal point, thousands grouped.
  function number(value) {
    if (typeof value !== "number") return String(value);
    if (!Number.isInteger(value)) return String(value);
    return Math.abs(value) >= 10000 ? grouped(value) : String(value);
  }

  // An amount with two decimals, rounded half up, thousands grouped.
  function money(value, currency) {
    const code = currency || "USD";
    const cents = Math.floor(value * 100 + 0.5);
    const symbol = SYMBOLS[code] || `${code} `;
    return `${symbol}${grouped(Math.floor(cents / 100))}.${String(cents % 100).padStart(2, "0")}`;
  }

  // A price per million tokens, printed as published.
  function rate(value, currency) {
    return `${SYMBOLS[currency] || `${currency} `}${number(value)}`;
  }

  function fill(template, values) {
    return Object.entries(values).reduce((text, [key, value]) => text.split(`{${key}}`).join(String(value)), template);
  }

  function cliffMessages(cliffs, texts, lang) {
    return (cliffs || []).map((cliff) => {
      const key = cliff.kind === "size" ? `size_${cliff.state}` : cliff.kind;
      const values = Object.fromEntries(Object.entries(cliff).map(([name, value]) => [name, number(value)]));
      return fill(texts.cliffs[key][lang], values);
    });
  }

  // Lines {code, tone, text}; tone is warn (costs more or takes something away), good or info.
  // `dimensions` maps strength ids to their bilingual labels.
  function migrationLines(migration, texts, dimensions, lang) {
    if (!migration) return [];
    const words = texts.migration;
    const comma = lang === "zh" ? "、" : ", ";
    const lines = [];
    const add = (code, tone, values) => lines.push({ code, tone, text: fill(words[code][lang], values || {}) });
    // A label inside a sentence: English labels lose their capital, acronyms keep it.
    const inList = (text) => (lang === "en" && /^[A-Z][a-z]/.test(text) ? text[0].toLowerCase() + text.slice(1) : text);
    const named = (table, items) => items.map((item) => inList((table[item] && table[item][lang]) || item)).join(comma);

    add(`target_${migration.basis}`, "info", { to: migration.to.name });
    // The replacement is still callable but no longer the model to move to.
    if (["legacy", "deprecated"].includes(migration.target_status) && words.target_aging) add("target_aging", "warn", { to: migration.to.name });

    const price = migration.price;
    if (price == null) add("price_unknown", "info");
    else {
      const factors = [price.input_factor, price.output_factor];
      const values = {
        input_from: rate(price.from.input, price.from.currency),
        input_to: rate(price.to.input, price.to.currency),
        output_from: rate(price.from.output, price.from.currency),
        output_to: rate(price.to.output, price.to.currency),
        input_factor: number(price.input_factor),
        output_factor: number(price.output_factor),
      };
      if (factors.every((factor) => factor === 1)) add("price_same", "info", values);
      else add("price", factors.some((factor) => factor != null && factor > 1) ? "warn" : "good", values);
    }

    const cost = migration.cost;
    if (cost && cost.factor != null && cost.factor !== 1) {
      add("cost", cost.factor > 1 ? "warn" : "good", {
        from: money(cost.from_monthly_usd),
        to: money(cost.to_monthly_usd),
        factor: number(cost.factor),
      });
    }

    for (const [field, code] of [["context", "context"], ["max_output", "output"]]) {
      const before = migration[field].from;
      const after = migration[field].to;
      if (before == null || after == null || before === after) continue;
      const smaller = after < before;
      add(smaller ? `${code}_smaller` : `${code}_larger`, smaller ? "warn" : "good", { from: number(before), to: number(after) });
    }

    if (migration.inputs_lost.length) add("inputs_lost", "warn", { items: named(texts.inputs, migration.inputs_lost) });
    if (migration.features_lost.length) add("features_lost", "warn", { items: named(texts.features, migration.features_lost) });
    if (migration.strengths_lost.length) add("strengths_lost", "warn", { items: named(dimensions, migration.strengths_lost) });

    if (migration.inputs_gained.length) add("inputs_gained", "good", { items: named(texts.inputs, migration.inputs_gained) });
    if (migration.features_gained.length) add("features_gained", "good", { items: named(texts.features, migration.features_gained) });
    if (migration.strengths_gained.length) add("strengths_gained", "good", { items: named(dimensions, migration.strengths_gained) });

    const index = migration.index;
    if (index.from != null && index.to != null && index.from !== index.to) {
      add("index", index.to > index.from ? "good" : "warn", { from: number(index.from), to: number(index.to) });
    }

    add("not_covered", "info");
    return lines;
  }

  const separator = (lang) => (lang === "zh" ? "、" : ", ");

  // Why a step of engine.route stands where it does, one sentence per reason.
  function routeWhy(step, texts, lang) {
    const table = texts.route;
    return (step.why || []).map((reason) =>
      fill(table.why[reason.code][lang], {
        ...reason,
        spread: "for" in reason ? table.spread[reason.for][lang] : "",
        past: (reason.past || []).join(separator(lang)),
      })
    );
  }

  function routeWarning(warning, texts, lang) {
    return fill(texts.route.warnings[warning.code][lang], warning);
  }

  // Why a model was left out of a route.
  function routeExcluded(item, texts, lang) {
    const table = texts.route;
    const detail = item.detail;
    return fill(table.excluded[item.reason][lang], {
      unmet: (item.unmet || []).map((name) => table.constraints[name][lang]).join(separator(lang)),
      detail: detail ? (lang === "zh" ? `（${detail}）` : ` (${detail})`) : "",
    });
  }

  // Render engine.review as a headline, lines per model and a list of new models.
  function reviewLines(result, texts, lang) {
    const table = texts.review;
    const sentence = (finding) => {
      let code = finding.code;
      let values = {};
      if (["retired", "deprecated", "legacy"].includes(code)) {
        const target = finding.replacement;
        values = { target: target ? fill(table.targets[finding.basis][lang], target) : "", retires: finding.retires ?? null, days_left: finding.days_left ?? null };
        if (code === "deprecated" && !finding.retires) code = "deprecated_undated";
      } else if (code === "changed") {
        values = { date: finding.date, summary: finding.summary[lang] };
      } else if (code === "successor" || code === "cheaper_peer") {
        values = { ...finding.model, from: number(finding.index.from), to: number(finding.index.to), saving: finding.saving_percent };
        if (code === "successor" && finding.saving_percent > 0) code = "successor_cheaper";
      } else {
        values = { verified: finding.verified || "" };
      }
      return fill(table.findings[code][lang], values);
    };
    return {
      headline: fill(table.summary[result.attention ? "attention" : "clear"][lang], result.summary),
      items: result.items.map((item) => ({
        query: item.query,
        name: item.model ? item.model.name : item.query,
        lines: item.findings.map((finding) => ({ code: finding.code, tone: finding.tone, text: sentence(finding) })),
      })),
      new_models: result.new_models.map((entry) => fill(table.summary.new_model[lang], { date: entry.date, summary: entry.summary[lang] })),
    };
  }

  return { number, money, rate, cliffMessages, migrationLines, routeWhy, routeWarning, routeExcluded, reviewLines };
});
