/* Interactive pages: decision desk, cost table, agent team, lifecycle check, compare.
   On the static site everything is computed in the browser by engine.js over one catalog
   document. On the service the same rules run on the server (catalog/engine.py, kept equal
   by parity tests): a page posts its form to /web/query and receives the result with only
   the model records that result shows, so the catalog is never sent to the browser whole. */
(() => {
  "use strict";

  const E = window.LLMHubEngine;
  // Wording for price steps and migration briefs, and gateway configuration.
  const B = window.LLMHubBriefs;
  const X = window.LLMHubExporters;
  // Interface texts (texts.js): the Chinese source on Chinese pages, English under /en.
  const T = window.LLMHubT || ((zh, vars) => (vars ? zh.replace(/\{(\w+)\}/g, (match, key) => (key in vars ? vars[key] : match)) : zh));
  const lang = document.documentElement.lang.toLowerCase().startsWith("en") ? "en" : "zh";
  const body = document.body;
  const base = body.dataset.base || "";
  // Page links carry the language (/en/...); static assets and the catalog do not.
  const prefix = body.dataset.prefix ?? base;
  const page = body.dataset.page;
  const isStatic = body.hasAttribute("data-static");
  // The service signs every page; its queries send the signature back (web_queries.py).
  const pageToken = body.dataset.token || "";
  const remote = !isStatic && Boolean(pageToken);
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const href = (path) => prefix + path + (isStatic && !path.includes(".") ? "/" : "");
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const MODALITY = { text: T("文本"), image: T("图片"), audio: T("音频"), video: T("视频"), file: T("文件") };
  const FEATURE = { tool_calling: T("工具调用"), structured_output: T("结构化输出"), streaming: T("流式输出"), batch: T("批处理"), prompt_caching: T("提示缓存"), fine_tuning: T("微调") };
  const WEIGHTS = { open: T("开放权重"), restricted: T("受限开放"), closed: T("仅 API"), unknown: T("未说明") };
  const STATUS = { announced: T("已公布"), preview: T("预览"), active: T("可用"), legacy: T("旧版"), deprecated: T("已废弃"), retired: T("已下线"), unknown: T("待确认") };
  // The interface names the three kinds of evidence itself; other bases use the catalog label.
  const BASIS = { benchmark: T("基准实测"), provider_declared: T("厂商声明"), rule_derived: T("规格推导") };
  const SYMBOL = { USD: "$", CNY: "¥", EUR: "€" };
  const PRIMARY = T("首选");
  const LIST = T("、");
  // Catalog texts come in both languages; sentences run together in Chinese and take a space in English.
  const loc = (pair) => (lang === "en" ? pair.en ?? pair.zh : pair.zh);
  const GAP = lang === "en" ? " " : "";
  const sentence = (text) => (lang === "en" ? text.charAt(0).toUpperCase() + text.slice(1) : text);

  let doc = null;
  let dims = {};
  let bases = {};
  // Model records received with answers, by slug (the service sends only those an answer shows).
  const records = new Map();

  class QueryError extends Error {
    constructor(status) { super(String(status)); this.status = status; }
  }
  async function getJson(url, options = {}) {
    const response = await fetch(url, { ...options, headers: { Accept: "application/json", ...(pageToken ? { "X-Page-Token": pageToken } : {}), ...(options.headers || {}) } });
    if (!response.ok) throw new QueryError(response.status);
    return response.json();
  }
  // The same question either way: answered here from the whole catalog, or by the service.
  const local = {
    decide: (q) => E.decide(doc.models, q.wanted, doc.today, q.priority, q.constraints, q.workload),
    cost: (q) => E.costTable(doc.models, q.workload, doc.today, q.wanted),
    team: (q) => {
      const only = q.pool.length ? E.resolveSlugs(doc.models, q.pool) : null;
      const roles = doc.roles.filter((role) => q.roles.includes(role.id));
      return {
        plan: E.planTeam(doc.models, roles, doc.today, { open_weights: q.open_weights, only }, null, q.priority),
        missing: q.pool.filter((id) => !E.resolve(doc.models, id)),
        only_count: only ? only.length : null,
      };
    },
    route: (q) => E.route(doc.models, q.ids, q.wanted, doc.today, q.priority, q.constraints, null, q.diversify, q.shared_endpoint ? Object.fromEntries(q.ids.map((id) => [id, q.shared_endpoint])) : null),
    review: (q) => E.review(doc.models, q.ids, doc.today, doc.changes, q.since),
    check: (q) => E.check(doc.models, q.query, doc.today),
    compare: (q) => ({
      slugs: q.slugs.map((slug) => E.resolve(doc.models, slug)).filter(Boolean).map((model) => model.slug),
      options: doc.models.filter((model) => !model.archived),
    }),
  };
  async function ask(kind, params) {
    if (!remote) return local[kind](params);
    const answer = await getJson(`${base}/web/query`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, params }) });
    for (const [slug, model] of Object.entries(answer.models || {})) records.set(slug, model);
    return answer.result;
  }
  // Only the newest question for a part of the page may write to it.
  const newest = new WeakMap();
  // An answer written without asking (an empty form) also outdates the questions before it.
  const show = (output, html) => { newest.set(output, null); output.innerHTML = html; };
  async function answerFor(output, kind, params) {
    const mine = {};
    newest.set(output, mine);
    try {
      const result = await ask(kind, params);
      return newest.get(output) === mine ? result : null;
    } catch (error) {
      if (newest.get(output) !== mine) return null;
      const message = error.status === 403 ? T("页面打开太久了，刷新后再试。") : error.status === 429 ? T("查询太频繁，稍等一下再试。") : T("没有取到结果。检查网络后再试。");
      output.innerHTML = `<p class="notice">${esc(message)}</p>`;
      return null;
    }
  }

  function tokens(value) {
    if (!value) return T("未收录");
    if (lang === "en") {
      // 1,050,000 -> 1.05M, 256,000 -> 256K; same rounding as the server (web.py).
      if (value >= 999950) return `${Math.round(value / 10000) / 100}M`;
      if (value >= 10000) return `${Math.round(value / 100) / 10}K`;
      return value.toLocaleString("en-US");
    }
    if (value >= 10000) return `${(value / 10000).toFixed(1).replace(/\.0$/, "")} 万`;
    return value.toLocaleString("en-US");
  }
  function money(value, currency = "USD") {
    if (value == null) return "—";
    const symbol = SYMBOL[currency] || `${currency} `;
    if (value >= 100) return symbol + Math.round(value).toLocaleString("en-US");
    if (value >= 1) return symbol + value.toFixed(2);
    return symbol + Number(value.toPrecision(2)).toString();
  }
  const rate = (value, currency) => (value == null ? "—" : (SYMBOL[currency] || "") + Number(value.toFixed(4)).toString());
  const mark = (basis) => `<span class="mark mark-${esc(basis)}" role="img" aria-label="${esc(bases[basis])}" title="${esc(bases[basis])}"></span>`;
  const number = (form, name) => {
    const raw = form.elements[name]?.value;
    return raw === "" || raw == null ? null : Math.max(0, Number(raw));
  };
  const bySlug = (slug) => records.get(slug) || doc.models.find((model) => model.slug === slug);
  const logo = (model) =>
    model.logo && model.logo.startsWith("/static/")
      ? `<img class="logo" src="${base}${esc(model.logo)}" alt="" width="20" height="20">`
      : `<span class="logo logo-initial" aria-hidden="true">${esc(model.provider_name[0])}</span>`;
  const fixed = (value) => Number(value.toFixed(1)).toString();
  const condition = (conditions, names) => names.map((name) => conditions[name]).find((value) => value != null);
  function tierLabel(model, cost) {
    const tier = model.price.tiers.find((item) => item.name === cost.tier) || {};
    const rules = tier.conditions || {};
    const parts = [];
    const low = condition(rules, ["min_input_tokens", "min_prompt_tokens", "min_tokens"]);
    const high = condition(rules, ["max_input_tokens", "max_prompt_tokens", "max_tokens"]);
    if (low) parts.push(T("单次输入超过 {size} 的档位", { size: tokens(low) }));
    if (high) parts.push(T("单次输入不超过 {size} 的档位", { size: tokens(high) }));
    if (rules.effective_until) parts.push(T("{date} 前有效的价格", { date: rules.effective_until }));
    if (rules.effective_from) parts.push(T("{date} 起的价格", { date: rules.effective_from }));
    if (rules.window) parts.push(T("非高峰时段"));
    return sentence(parts.join(T("，"))) || (model.price.tiers.length > 1 ? T("标准档") : T("统一价"));
  }
  function measured(model) {
    return model.benchmarks.filter((item) => item.reported_by === "independent" && item.id !== doc.general_index);
  }
  function indexFact(model) {
    if (model.index == null) return `<div><dt>${T("独立能力指数")}</dt><dd><span class="muted">${T("还没有实测")}</span></dd></div>`;
    // The service sends the place with the record; the static site ranks the catalog it holds.
    const board = doc.models.filter((item) => !item.archived && item.index != null).sort((a, b) => b.index - a.index);
    const place = model.index_place ?? board.findIndex((item) => item.slug === model.slug) + 1;
    const total = model.index_total ?? board.length;
    // Only percentages carry a percent sign: ratings and indexes are bare numbers.
    const units = Object.fromEntries(doc.benchmarks.map((item) => [item.id, item.unit]));
    const extra = measured(model).map((item) => `${esc(item.name.replace(/ \(.*\)$/, ""))} ${fixed(item.score)}${units[item.id] === "%" ? "%" : ""}`).join(" · ");
    const source = '<a href="https://epoch.ai/eci" target="_blank" rel="noopener noreferrer">Epoch Capabilities Index</a>';
    return `<div><dt>${T("独立能力指数")}</dt><dd><b>${fixed(model.index)}</b>${place ? `<small>${T("在 {total} 个有实测的在售模型中排第 {place}。{source}", { total, place, source })}</small>` : ""}${extra ? `<small>${extra}</small>` : ""}</dd></div>`;
  }
  const listOf = (text) => [...new Set(text.split(/[\n,，;；]+/).map((item) => item.trim()).filter(Boolean))];
  const reasons = (list) => list.map((reason) => loc(doc.texts.reasons[reason.code]).replace(/\{(\w+)\}/g, (_, key) => reason[key]));
  const notes = (cost, keep = () => true) => (cost ? cost.notes.filter(keep).map((note) => loc(doc.texts.cost_notes[note])) : []);
  // Where the price jumps for this workload: a size threshold crossed or close, a dated rise, peak hours.
  const cliffs = (cost) => (cost && B && doc.texts.cliffs ? B.cliffMessages(cost.cliffs, doc.texts, lang).map((line) => `<small class="cliff">${esc(line)}</small>`).join("") : "");

  // What moving to another model changes. The page already says which replacement the provider names,
  // so that line is dropped; a target chosen here keeps its line, which says why it was chosen.
  function migrationHtml(migration) {
    if (!migration || !B || !doc.texts.migration) return "";
    const labels = Object.fromEntries(doc.dimensions.map((item) => [item.id, item.label]));
    const lines = B.migrationLines(migration, doc.texts, labels, lang).filter((line) => line.code !== "target_official");
    const target = `<a href="${href(`/models/${migration.to.slug}`)}">${esc(migration.to.name)}</a>`;
    return `<h3 class="brief-title">${T("换到 {model} 会有这些变化", { model: target })}</h3><ul class="brief">${lines.map((line) => `<li class="brief-${esc(line.tone)}">${esc(line.text)}</li>`).join("")}</ul>`;
  }

  // The routing block as plain JSON, or as configuration for the gateway or SDK chosen in the form.
  function configHtml(target, json, make) {
    if (!target || !X || !X.TARGETS[target]) {
      return `<figure class="snippet-wide"><pre><code>${esc(json)}</code></pre><button class="copy" type="button" data-copy="${esc(json)}">${T("复制 JSON")}</button></figure>`;
    }
    const result = make(target);
    return `<figure class="snippet-wide"><pre><code>${esc(result.content)}</code></pre><button class="copy" type="button" data-copy="${esc(result.content)}">${T("复制配置")}</button></figure>
      <ul class="brief">${result.notes.map((note) => `<li>${esc(loc(note))}</li>`).join("")}</ul>
      <p class="source-note"><a href="${esc(result.doc)}" target="_blank" rel="noopener noreferrer">${T("{tool} 的官方文档", { tool: esc(result.title) })}</a></p>`;
  }

  function claims(matched, withSummary) {
    if (!matched.length) return "";
    return `<ul class="${withSummary ? "evidence evidence-compact" : "claims"}">${matched
      .map((claim) =>
        withSummary
          ? `<li><p class="evidence-what">${mark(claim.basis)}<b>${esc(dims[claim.dimension])}</b><span>${esc(bases[claim.basis])}</span></p><p class="evidence-why">${esc(loc(claim.summary))}</p>${claim.evidence_url ? `<a class="evidence-source" href="${esc(claim.evidence_url)}" target="_blank" rel="noopener noreferrer">${esc(claim.basis === "rule_derived" ? T("所依据的规格来源") : claim.source_name)}</a>` : ""}</li>`
          : `<li>${mark(claim.basis)}<span>${esc(dims[claim.dimension])}</span></li>`
      )
      .join("")}</ul>`;
  }
  function costText(cost, reference) {
    if (!cost) return T("价格未收录");
    const native = cost.currency === "USD" ? "" : T("（{amount}）", { amount: money(cost.monthly, cost.currency) });
    const values = { amount: `<b>${money(cost.monthly_usd)}</b>`, native };
    return reference ? T("按参考用量约 {amount} / 月{native}", values) : T("按你的用量约 {amount} / 月{native}", values);
  }
  function entryLine(entry, label) {
    return `<li><span class="side-label">${esc(label)}</span><a href="${href(`/models/${entry.slug}`)}">${esc(entry.name)}</a><span class="muted">${esc(entry.provider_name)}${entry.cost ? ` · ${T("{amount} / 月", { amount: money(entry.cost.monthly_usd) })}` : ""}</span></li>`;
  }

  /* ---- Decision desk ---------------------------------------------------- */
  // Strengths the form asks for: ticked options plus what the free-text task maps to.
  function wantedFrom(form) {
    const ticked = $$('input[name="strength"]:checked', form).map((input) => input.value);
    const task = form.elements.task ? form.elements.task.value.trim() : "";
    const read = task ? E.interpretTask(task, doc.task_keywords) : [];
    const note = $("#task-read");
    if (note) {
      note.textContent = !task
        ? ""
        : read.length
          ? T("识别为：{list}。不对的话，直接点下面的选项。", { list: read.map((id) => dims[id]).join(LIST) })
          : T("没有从这句话里识别出明确的要求，直接点下面的选项。");
    }
    return doc.dimensions.map((item) => item.id).filter((id) => ticked.includes(id) || read.includes(id));
  }

  // How a candidate differs from the pick, in the terms the rule uses.
  function versus(pick, entry) {
    const parts = [];
    if (entry.matched.length < pick.matched.length) parts.push(T("有证据的要求更少（{matched}/{wanted}）", { matched: entry.matched.length, wanted: pick.matched.length }));
    else if (entry.evidence_weight !== pick.evidence_weight) parts.push(entry.evidence_weight > pick.evidence_weight ? T("证据更强") : T("证据更弱"));
    else if (entry.index != null && pick.index != null && entry.index !== pick.index) {
      const gap = fixed(Math.abs(entry.index - pick.index));
      parts.push(entry.index > pick.index ? T("证据相同，指数高 {gap}", { gap }) : T("证据相同，指数低 {gap}", { gap }));
    } else parts.push(T("证据相同"));
    const mine = pick.cost && pick.cost.monthly_usd;
    const theirs = entry.cost && entry.cost.monthly_usd;
    if (theirs == null) parts.push(T("没有价格记录"));
    else if (mine != null && mine > 0 && theirs !== mine) {
      const ratio = theirs / mine;
      parts.push(ratio >= 1.5 ? T("贵 {times} 倍", { times: fixed(ratio) }) : ratio > 1 ? T("贵 {percent}%", { percent: Math.round((ratio - 1) * 100) }) : T("便宜 {percent}%", { percent: Math.round((1 - ratio) * 100) }));
    } else if (mine != null && theirs === mine) parts.push(T("价格相同"));
    return parts.join(T("，"));
  }

  function deskState(form) {
    const wanted = wantedFrom(form);
    const priority = form.elements.priority.value || "balanced";
    const constraints = {
      min_context: Number(form.elements.min_context.value) || null,
      open_weights: form.elements.open_weights.checked ? true : null,
      inputs: form.elements.vision.checked ? ["image"] : [],
      max_monthly_usd: number(form, "budget"),
    };
    const input = number(form, "input_tokens");
    const output = number(form, "output_tokens");
    const requests = number(form, "requests");
    const cached = number(form, "cached");
    const workload =
      input == null && output == null && requests == null
        ? null
        : { input_tokens: input ?? 3000, output_tokens: output ?? 1000, requests: requests || 1000, cached_fraction: Math.min((cached || 0) / 100, 1) };
    return { wanted, priority, constraints, workload };
  }

  async function renderDesk(form, output) {
    const state = deskState(form);
    const priority = doc.priorities.find((item) => item.id === state.priority);
    $("#priority-rule").textContent = loc(priority.rule);
    const decision = await answerFor(output, "decide", state);
    if (!decision) return;
    const title = state.wanted.length ? state.wanted.map((id) => dims[id]).join(" + ") : T("综合能力");
    if (!decision.pick) {
      output.innerHTML = `<header class="section-head"><h2>${esc(title)}</h2><p>${esc(reasons(decision.reasons).join(GAP))}</p></header><div class="empty"><h3>${T("换个条件再试")}</h3><p>${T("去掉一项长处，或放宽上下文、开放权重、看图这些约束。")}</p></div>`;
      return;
    }
    const pick = decision.pick;
    const model = bySlug(pick.slug);
    const why = reasons(decision.reasons);
    const side = [];
    if (decision.alternatives.cheaper) side.push(entryLine(decision.alternatives.cheaper, T("更便宜")));
    if (decision.alternatives.stronger) side.push(entryLine(decision.alternatives.stronger, T("证据更强", null, "label")));
    const fallbacks = decision.fallbacks.map((entry, order) => entryLine(entry, T("备用 {order}", { order: order + 1 })));
    const ranked = decision.ranking.slice(0, 8);
    output.innerHTML = `
      <header class="section-head"><h2>${esc(title)}</h2><p>${T("{label}：{rule}在 {count} 个有证据的模型里选出。", { label: esc(loc(priority.label)), rule: esc(loc(priority.rule)), count: decision.considered })}</p></header>
      <div class="answer">
        <div class="answer-main">
          <p class="row-provider">${logo(model)}${esc(model.provider_name)}</p>
          <h3 class="answer-name"><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></h3>
          <p class="answer-summary">${esc(loc(model.summary))}</p>
          <p class="answer-id"><code class="api-id api-id-large">${esc(model.id)}</code><button class="copy" type="button" data-copy="${esc(model.id)}">${T("复制 API ID")}</button><button class="pick" type="button" data-compare="${esc(model.slug)}" data-name="${esc(model.name)}" aria-pressed="false">${T("对比")}</button></p>
          <ul class="answer-why">${why.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
          ${claims(pick.matched, true)}
        </div>
        <aside class="answer-side">
          <dl class="answer-facts">
            <div><dt>${T("成本")}</dt><dd>${costText(pick.cost, decision.workload_is_reference)}${notes(pick.cost).map((line) => `<small>${esc(line)}</small>`).join("")}${cliffs(pick.cost)}</dd></div>
            ${indexFact(model)}
            <div><dt>${T("上下文")}</dt><dd>${tokens(model.context)}${model.context ? " tokens" : ""}</dd></div>
            <div><dt>${T("单价")}</dt><dd>${model.price ? `${T("{input} 入 · {output} 出", { input: rate(model.price.tiers[0].input, model.price.currency), output: rate(model.price.tiers[0].output, model.price.currency) })}<small>${T("每百万 tokens，首档")}</small>` : T("未收录")}</dd></div>
          </dl>
          ${side.length ? `<h4>${T("换个取舍")}</h4><ul class="side-list">${side.join("")}</ul>` : ""}
          ${fallbacks.length ? `<h4>${T("它不可用时")}</h4><ul class="side-list">${fallbacks.join("")}</ul><p class="source-note">${T("备用模型来自其他厂商，避免同一家故障时一起失效。")}</p>` : ""}
        </aside>
      </div>
      <h3 class="list-title">${T("全部候选")}</h3>
      <ol class="ledger">${ranked.map((entry, order) => rowHtml(bySlug(entry.slug), entry.matched, order + 1, state.workload, order ? versus(pick, entry) : PRIMARY)).join("")}</ol>`;
    window.dispatchEvent(new Event("llmhub:rendered"));
  }

  function rowHtml(model, matched, order, workload, compared) {
    const cost = E.estimateCost(model, workload || doc.reference_workload, doc.today);
    const shown = matched.length ? matched : Object.values(E.bestClaims(model)).slice(0, 6);
    return `<li class="row">${order ? `<span class="row-rank">${order}</span>` : ""}
      <div class="row-main"><p class="row-provider">${logo(model)}${esc(model.provider_name)}</p><h3><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></h3><p class="row-summary">${esc(loc(model.summary))}</p><code class="api-id">${esc(model.id)}</code>${compared ? `<p class="row-versus">${compared === PRIMARY ? PRIMARY : T("和首选比：{difference}", { difference: esc(compared) })}</p>` : ""}</div>
      <div class="row-claims">${claims(shown, false)}</div>
      <dl class="row-specs"><div><dt>${T("能力指数")}</dt><dd>${model.index == null ? `<span class="muted">${T("未实测")}</span>` : fixed(model.index)}</dd></div><div><dt>${workload ? T("你的用量") : T("参考用量")}</dt><dd>${cost ? T("{amount} / 月", { amount: money(cost.monthly_usd) }) : `<span class="muted">${T("价格未收录")}</span>`}</dd></div></dl>
      <button class="pick" type="button" data-compare="${esc(model.slug)}" data-name="${esc(model.name)}" aria-pressed="false">${T("对比")}</button></li>`;
  }

  function syncUrl(form) {
    const query = new URLSearchParams();
    for (const [key, value] of new FormData(form)) if (value !== "" && !(key === "priority" && value === "balanced")) query.append(key, value);
    // A box that starts ticked and was cleared is recorded, so a reload does not tick it again.
    for (const element of form.elements) {
      if (element.type === "checkbox" && element.defaultChecked && !query.has(element.name)) query.append(element.name, "off");
    }
    history.replaceState(null, "", `${location.pathname}${query.size ? `?${query}` : ""}`);
    // The language switch in the masthead follows the address (hub.js).
    window.dispatchEvent(new Event("llmhub:url"));
  }
  function restore(form) {
    const query = new URLSearchParams(location.search);
    if (![...query.keys()].length) return;
    for (const element of form.elements) {
      // Only fields named in the address are restored; the rest keep their defaults.
      if (!element.name || !query.has(element.name)) continue;
      const values = query.getAll(element.name).flatMap((value) => value.split(","));
      if (element.type === "checkbox" || element.type === "radio") element.checked = values.includes(element.value);
      else element.value = query.get(element.name);
    }
  }
  // Under every computed answer: one line that opens a filled-in issue for this exact page.
  const ISSUES = "https://github.com/yunbaozhou/llm-hub/issues/new";
  function invite(output) {
    if (!output || output.querySelector("[data-feedback]")) return;
    output.insertAdjacentHTML(
      "beforeend",
      `<p class="feedback">${T("这个答案不对，或者缺了你要的模型？{link}，一分钟就够。", { link: `<a data-feedback href="${ISSUES}?template=answer_feedback.yml" target="_blank" rel="noopener noreferrer">${T("告诉我们")}</a>` })}</p>`
    );
  }
  // The address is read when the link is used, so it carries the choices on screen at that moment.
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-feedback]");
    if (link) link.href = `${ISSUES}?template=answer_feedback.yml&page=${encodeURIComponent(location.href)}`;
    const example = event.target.closest("[data-example]");
    const form = example && example.closest("form");
    if (form && form.elements.task) {
      form.elements.task.value = example.textContent.trim();
      form.elements.task.dispatchEvent(new Event("input", { bubbles: true }));
      form.elements.task.focus();
    }
  });

  // My models: what needs action among the ids the visitor uses, and what changed for them.
  async function renderReview(form, output) {
    const ids = listOf(form.elements.models.value);
    if (!ids.length) {
      show(output, `<div class="empty"><h3>${T("先贴入你在用的模型")}</h3><p>${T("每行一个模型 ID。")}</p></div>`);
      return;
    }
    const result = await answerFor(output, "review", { ids, since: form.elements.since.value || null });
    if (!result) return;
    const brief = B.reviewLines(result, doc.texts, lang);
    const cards = result.items
      .map((item, place) => {
        const lines = brief.items[place].lines;
        const title = item.model ? `<a href="${href(`/models/${item.model.slug}`)}">${esc(item.model.name)}</a>` : `<code>${esc(item.query)}</code>`;
        const state = item.found ? STATUS[item.verdict] || loc(doc.texts.verdicts[item.verdict] || {}) || item.verdict : T("未收录");
        const body = lines.length ? `<ul class="brief">${lines.map((line) => `<li class="brief-${esc(line.tone)}">${esc(line.text)}</li>`).join("")}</ul>` : `<p class="review-clear">${T("在售，没有需要处理的事。")}</p>`;
        const warn = lines.some((line) => line.tone === "warn");
        return `<article class="review-item${warn ? " review-warn" : ""}"><h3>${title}<small>${item.model ? `${esc(item.model.provider_name)} · <code>${esc(item.query)}</code> · ` : ""}${esc(state)}</small></h3>${body}</article>`;
      })
      .join("");
    const news = brief.new_models.length
      ? `<header class="section-head section-head-gap"><h2>${T("你在用的厂商新发布的模型")}</h2></header><ul class="brief">${brief.new_models.map((line, place) => `<li><a href="${href(`/models/${result.new_models[place].model.slug}`)}">${esc(line)}</a></li>`).join("")}</ul>`
      : "";
    const range = result.since ? T("变化从 {date} 算起。", { date: esc(result.since) }) : T("变化取最近 {days} 天的记录。", { days: 120 });
    output.innerHTML = `<header class="section-head"><h2>${esc(brief.headline)}</h2><p>${range}${GAP}${T("今天是 {date}。", { date: esc(result.today) })}</p></header>
      <div class="review">${cards}</div>${news}`;
  }

  function bind(form, render) {
    restore(form);
    const update = () => { render(); syncUrl(form); };
    // Each change is a request to the service there, so typing waits for a pause.
    let waiting = 0;
    const later = () => { clearTimeout(waiting); waiting = setTimeout(update, 220); };
    form.addEventListener("input", remote ? later : update);
    form.addEventListener("submit", (event) => { event.preventDefault(); clearTimeout(waiting); update(); });
    return render();
  }

  /* ---- Cost table ------------------------------------------------------- */
  async function renderCost(form, output) {
    const workload = {
      input_tokens: number(form, "input_tokens") ?? 0,
      output_tokens: number(form, "output_tokens") ?? 0,
      requests: number(form, "requests") || 1,
      cached_fraction: Math.min((number(form, "cached") || 0) / 100, 1),
    };
    const wanted = form.elements.strength.value ? [form.elements.strength.value] : [];
    const rows = await answerFor(output, "cost", { workload, wanted });
    if (!rows) return;
    if (!rows.length) {
      output.innerHTML = `<div class="empty"><h3>${T("没有可比价的模型")}</h3><p>${T("换一项长处，或清空筛选。")}</p></div>`;
      return;
    }
    const top = rows[rows.length - 1].cost.monthly_usd || 1;
    output.innerHTML = `<header class="section-head"><h2>${T("{count} 个模型，从便宜到贵", { count: rows.length })}</h2><p>${T("每月 {requests} 次请求，每次输入 {input}、输出 {output} tokens。人民币价格按 1 美元 = 7 元的固定参考汇率折算，只用于并排比较。", { requests: workload.requests.toLocaleString("en-US"), input: workload.input_tokens.toLocaleString("en-US"), output: workload.output_tokens.toLocaleString("en-US") })}</p></header>
      <div class="table-scroll"><table class="cost"><thead><tr><th scope="col">${T("模型", null, "column")}</th><th scope="col">${T("每月")}</th><th scope="col"><span class="visually-hidden">${T("相对成本")}</span></th><th scope="col">${T("每次请求")}</th><th scope="col">${T("适用档位与说明")}</th></tr></thead><tbody>${rows
        .map(
          ({ model, cost }) => `<tr><th scope="row"><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a><small>${esc(model.provider_name)} · <code>${esc(model.id)}</code></small></th>
            <td class="num"><b>${money(cost.monthly_usd)}</b>${cost.currency === "USD" ? "" : `<small>${money(cost.monthly, cost.currency)}</small>`}</td>
            <td class="bar-cell"><meter min="0" max="${top}" value="${cost.monthly_usd}">${money(cost.monthly_usd)}</meter></td>
            <td class="num">${money(cost.per_request, cost.currency)}</td>
            <td>${esc(tierLabel(model, cost))}${notes(cost, (note) => model.price.tiers.length > 1 || note !== "tiered").map((line) => `<small>${esc(line)}</small>`).join("")}${cliffs(cost)}</td></tr>`
        )
        .join("")}</tbody></table></div>`;
  }

  /* ---- Agent team ------------------------------------------------------- */
  async function renderTeam(form, output) {
    const chosen = $$('input[name="role"]:checked', form).map((input) => input.value);
    const roles = doc.roles.filter((role) => chosen.includes(role.id));
    if (!roles.length) {
      show(output, `<div class="empty"><h3>${T("先选至少一个角色")}</h3><p>${T("勾选队伍里实际存在的角色。")}</p></div>`);
      return;
    }
    const pool = listOf(form.elements.models.value);
    const team = await answerFor(output, "team", { roles: roles.map((role) => role.id), pool, open_weights: form.elements.open_weights.checked ? true : null, priority: form.elements.priority.value || null });
    if (!team) return;
    const { plan, missing } = team;
    const only = team.only_count != null;
    const routing = { source: "LLM Hub", generated: doc.today, routes: {} };
    // Each role's models in order, primary first, for the gateway export.
    const chains = {};
    const rows = plan.map(({ role, decision }) => {
      const info = doc.roles.find((item) => item.id === role);
      const priority = doc.priorities.find((item) => item.id === decision.priority);
      if (!decision.pick) return `<tr><th scope="row">${esc(loc(info.label))}<small>${esc(loc(info.description))}</small></th><td colspan="3">${esc(reasons(decision.reasons).join(GAP))}</td></tr>`;
      routing.routes[role] = { model: decision.pick.id, provider: decision.pick.provider, fallbacks: decision.fallbacks.map((item) => ({ model: item.id, provider: item.provider })) };
      chains[role] = [decision.pick, ...decision.fallbacks].map((item) => ({ id: item.id, provider: item.provider, query: item.id }));
      return `<tr><th scope="row">${esc(loc(info.label))}<small>${esc(loc(info.description))}</small><small>${T("需要：{list}", { list: info.strengths.map((id) => esc(dims[id])).join(LIST) })}</small></th>
        <td><a class="team-pick" href="${href(`/models/${decision.pick.slug}`)}">${esc(decision.pick.name)}</a><small>${esc(decision.pick.provider_name)} · <code>${esc(decision.pick.id)}</code></small>${claims(decision.pick.matched, false)}</td>
        <td>${esc(loc(priority.label))}<small>${esc(reasons(decision.reasons).join(GAP))}</small></td>
        <td>${decision.fallbacks.length ? decision.fallbacks.map((item) => `<a href="${href(`/models/${item.slug}`)}">${esc(item.name)}</a><small>${esc(item.provider_name)}</small>`).join("") : `<span class="muted">${T("没有其他厂商的候选")}</span>`}</td></tr>`;
    });
    const json = JSON.stringify(routing, null, 2);
    output.innerHTML = `${missing.length ? `<p class="notice">${T("目录里没有找到：{list}。其余 {count} 个模型参与配置。", { list: missing.map(esc).join(LIST), count: team.only_count })}</p>` : ""}<header class="section-head"><h2>${T("{count} 个角色的配置", { count: roles.length })}</h2><p>${only ? T("每个角色单独决策。备用模型优先取其他厂商里同样符合要求的；只在你给的模型里选。") : T("每个角色单独决策。备用模型优先取其他厂商里同样符合要求的。")}</p></header>
      <div class="table-scroll"><table class="reference team"><thead><tr><th scope="col">${T("角色")}</th><th scope="col">${T("用这个模型")}</th><th scope="col">${T("为什么")}</th><th scope="col">${T("不可用时")}</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>
      <header class="section-head section-head-gap"><h2>${T("路由表")}</h2><p>${T("角色到模型的映射，带备用顺序。可以直接放进你的智能体框架配置。")}</p></header>
      ${Object.keys(chains).length ? configHtml(form.elements.export.value, json, (target) => X.exportTeam(chains, target)) : ""}`;
  }

  /* ---- Route: order the caller's own models ----------------------------- */
  async function renderRoute(form, output) {
    const text = doc.texts.route;
    const ids = listOf(form.elements.models.value);
    const priority = doc.priorities.find((item) => item.id === (form.elements.priority.value || "balanced"));
    $("#priority-rule").textContent = loc(priority.rule);
    if (!ids.length) {
      show(output, `<div class="empty"><h3>${T("先贴入你能用的模型")}</h3><p>${T("每行一个模型 ID。")}</p></div>`);
      return;
    }
    const wanted = wantedFrom(form);
    const constraints = {
      min_context: Number(form.elements.min_context.value) || null,
      inputs: form.elements.vision.checked ? ["image"] : [],
    };
    const diversify = form.elements.diversify.checked;
    const exportTarget = form.elements.export.value;
    // The page asks one thing about endpoints: whether every model goes through the same one.
    const shared = form.elements.shared.checked ? T("同一个网关") : null;
    const result = await answerFor(output, "route", { ids, wanted, priority: priority.id, constraints, diversify, shared_endpoint: shared });
    if (!result) return;
    const excluded = result.excluded.length
      ? `<header class="section-head section-head-gap"><h2>${T("没有排进来的")}</h2><p>${T("这些不会出现在路由里。")}</p></header><ul class="side-list excluded">${result.excluded
          .map((item) => {
            const why = B.routeExcluded(item, doc.texts, lang);
            const next = item.reason === "retired" && item.replaced_by ? ` ${T("官方建议改用 {model}。", { model: `<code>${esc(item.replaced_by)}</code>` })}` : "";
            return `<li><span class="side-label"><code>${esc(item.query)}</code></span><span>${item.model ? `<a href="${href(`/models/${item.model.slug}`)}">${esc(item.model.name)}</a>${T("：")}` : ""}${esc(why)}${next}</span></li>`;
          })
          .join("")}</ul>`
      : "";
    if (!result.primary) {
      output.innerHTML = `<div class="empty"><h3>${T("清单里没有可用的模型")}</h3><p>${esc(reasons(result.reasons).join(GAP))}</p></div>${excluded}`;
      return;
    }
    const steps = [result.primary, ...result.fallbacks];
    const warnings = result.warnings
      .map((item) => {
        const add = result.suggestion && item.code !== "single_endpoint" ? ` ${T("可以加一个其他厂商的，例如 {model}（{id}）。", { model: `<a href="${href(`/models/${result.suggestion.slug}`)}">${esc(result.suggestion.name)}</a>`, id: `<code>${esc(result.suggestion.id)}</code>` })}` : "";
        return `<p class="notice">${esc(B.routeWarning(item, doc.texts, lang))}${add}</p>`;
      })
      .join("");
    const rows = steps
      .map((step, order) => {
        const flags = step.flags.map((flag) => `<small>${esc(loc(text.flags[flag]))}${flag === "deprecated" && step.retires ? ` ${T("{date} 下线。", { date: esc(step.retires) })}` : ""}</small>`).join("");
        return `<tr><th scope="row">${order ? T("备用 {order}", { order }) : `<b>${PRIMARY}</b>`}</th>
          <td><a class="team-pick" href="${href(`/models/${step.slug}`)}">${esc(step.name)}</a><small>${esc(step.provider_name)} · <code>${esc(step.query)}</code></small>${claims(step.matched, false)}${flags}<small class="placed">${esc(B.routeWhy(step, doc.texts, lang).join(GAP))}</small></td>
          <td class="num">${step.index == null ? `<span class="muted">${T("未实测")}</span>` : fixed(step.index)}</td>
          <td class="num">${step.cost ? T("{amount} / 月", { amount: money(step.cost.monthly_usd) }) : `<span class="muted">${T("价格未收录")}</span>`}</td></tr>`;
      })
      .join("");
    // The same models under each priority: what choosing another one would change.
    const orders = doc.priorities
      .map((item) => `<li${item.id === priority.id ? ' class="order-current"' : ""}><span class="side-label">${esc(loc(item.label))}</span><span>${(result.orders[item.id] || []).map((id) => `<code>${esc(id)}</code>`).join(" → ")}</span></li>`)
      .join("");
    const routing = { source: "LLM Hub", generated: doc.today, primary: result.primary.query, fallbacks: result.fallbacks.map((step) => step.query) };
    const json = JSON.stringify(routing, null, 2);
    output.innerHTML = `${warnings}<header class="section-head"><h2>${T("先用 {model}", { model: esc(result.primary.name) })}</h2><p>${esc(loc(priority.label))}${T("：")}${esc(reasons(result.reasons).join(GAP))}${GAP}${diversify ? T("每一步回退尽量换一家厂商，已废弃的排在最后。") : T("已废弃的排在最后。")}</p></header>
      <div class="table-scroll"><table class="reference team"><thead><tr><th scope="col">${T("顺序")}</th><th scope="col">${T("模型", null, "column")}</th><th scope="col">${T("能力指数")}</th><th scope="col">${T("参考用量")}</th></tr></thead><tbody>${rows}</tbody></table></div>
      <header class="section-head section-head-gap"><h2>${T("三种排法对照")}</h2><p>${T("同一组模型，换一个「看重什么」会怎么排。当前用的是加粗的那一行。")}</p></header>
      <ul class="side-list orders">${orders}</ul>
      ${excluded}
      <header class="section-head section-head-gap"><h2>${T("路由配置")}</h2><p>${exportTarget ? T("按所选工具的写法生成，首选在前。粘贴前看一下下面的说明。") : T("沿用你自己的写法，可以直接放进网关或路由器的主备配置。")}</p></header>
      ${configHtml(exportTarget, json, (target) => X.exportRoute(steps, target))}`;
  }

  /* ---- Lifecycle check -------------------------------------------------- */
  async function renderCheck(form, output) {
    const query = form.elements.model.value.trim();
    if (!query) { show(output, ""); return; }
    const result = await answerFor(output, "check", { query });
    if (!result) return;
    const verdict = doc.texts.verdicts[result.verdict];
    const message = (verdict && loc(verdict)) || STATUS[result.verdict] || result.verdict;
    if (!result.found) {
      output.innerHTML = `<div class="verdict verdict-unknown"><h2>${esc(message)}</h2><p>${T("没有找到「{query}」。检查拼写，或到{catalog}里找。它也可能是还没收录的新模型。", { query: esc(query), catalog: `<a href="${href("/models")}">${T("模型目录")}</a>` })}</p></div>`;
      return;
    }
    const lines = [];
    const matched = doc.texts.matched && doc.texts.matched[result.matched_by];
    if (matched) lines.push(esc(loc(matched)).replace("{query}", esc(query)).replace("{name}", esc(result.model.name)).replace("{id}", esc(result.model.id)).replace(/`([^`]+)`/g, "<code>$1</code>"));
    if (result.retires) lines.push(result.days_left >= 0 ? T("{date} 下线，还剩 {count} 天。", { date: esc(result.retires), count: result.days_left }) : T("已于 {date} 下线。", { date: esc(result.retires) }));
    if (result.replacement) lines.push(T("官方建议改用 {model}（{id}）。", { model: `<a href="${href(`/models/${result.replacement.slug}`)}">${esc(result.replacement.name)}</a>`, id: `<code>${esc(result.replacement.id)}</code>` }));
    else if (result.replaced_by) lines.push(T("官方建议改用 {id}（目录里还没有这个型号）。", { id: `<code>${esc(result.replaced_by)}</code>` }));
    const alt = result.alternatives && result.alternatives.pick;
    if (alt) {
      const model = `<a href="${href(`/models/${alt.slug}`)}">${esc(alt.name)}</a>`;
      const fallbacks = result.alternatives.fallbacks.map((item) => esc(item.name)).join(LIST);
      lines.push(fallbacks ? T("按同样的长处在当前模型里选，会是 {model}，备用 {fallbacks}。", { model, fallbacks }) : T("按同样的长处在当前模型里选，会是 {model}。", { model }));
    }
    output.innerHTML = `<div class="verdict verdict-${esc(result.verdict)}"><p class="row-provider">${esc(result.model.provider_name)} · <code>${esc(result.model.id)}</code></p><h2><a href="${href(`/models/${result.model.slug}`)}">${esc(result.model.name)}</a></h2><p class="verdict-line">${esc(message)}</p>${lines.map((line) => `<p>${line}</p>`).join("")}${migrationHtml(result.migration)}${noticeHtml(result)}</div>`;
  }

  // The provider's own page of deprecations and migration advice, for what a brief does not cover.
  function noticeHtml(result) {
    const source = result.verdict !== "current" && (doc.lifecycle_sources || {})[result.model.provider];
    return source ? `<p class="source-note">${T("厂商的下线与迁移公告：{link}", { link: `<a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.name)}</a>` })}</p>` : "";
  }

  // A deprecated or retired model's own page: what moving to its replacement changes.
  async function renderMigration(root) {
    const result = await answerFor(root, "check", { query: root.dataset.model });
    if (!result) return;
    const html = migrationHtml(result.migration);
    if (html) root.innerHTML = html + noticeHtml(result);
  }

  /* ---- Compare ---------------------------------------------------------- */
  async function renderCompare(root) {
    const slugs = (new URLSearchParams(location.search).get("models") || "").split(",").filter(Boolean).slice(0, 4);
    const found = await answerFor(root, "compare", { slugs });
    if (!found) return;
    const select = $("#compare-add");
    if (select) {
      select.innerHTML = `<option value="">${T("选择一个模型")}</option>` + found.options.map((model) => `<option value="${esc(model.slug)}">${esc(model.provider_name)} · ${esc(model.name)}</option>`).join("");
    }
    const models = found.slugs.map(bySlug);
    const field = $("#compare-models");
    if (field) field.value = models.map((model) => model.slug).join(",");
    const selected = $("#compare-selected");
    if (selected) selected.innerHTML = models.map((model) => `<li data-slug="${esc(model.slug)}">${esc(model.name)}<button type="button" class="link" data-remove="${esc(model.slug)}" aria-label="${T("移除 {name}", { name: esc(model.name) })}">${T("移除")}</button></li>`).join("");
    if (models.length < 2) return;
    const best = models.map((model) => E.bestClaims(model));
    const rowsFor = doc.dimensions.filter((dimension) => best.some((claimsOf) => claimsOf[dimension.id]));
    const span = models.length + 1;
    const cells = (fn, cls = "") => models.map((model, order) => `<td${cls ? ` class="${cls}"` : ""}>${fn(model, order)}</td>`).join("");
    const list = (values, labels) => (values && values.length ? values.map((value) => esc(labels[value] || value)).join(LIST) : T("未收录"));
    root.innerHTML = `<div class="compare-scroll"><table class="compare"><thead><tr><td></td>${models.map((model) => `<th scope="col"><span>${esc(model.provider_name)}</span><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></th>`).join("")}</tr></thead><tbody>
      <tr class="group"><th scope="rowgroup" colspan="${span}">${T("长处")}</th></tr>
      ${rowsFor.map((dimension) => `<tr><th scope="row">${esc(loc(dimension.label))}</th>${cells((_, order) => { const claim = best[order][dimension.id]; return claim ? `<p class="cell-basis">${mark(claim.basis)}${esc(bases[claim.basis])}</p><p class="cell-why">${esc(loc(claim.summary))}</p>` : `<span class="none" aria-label="${T("没有证据")}">—</span>`; })}</tr>`).join("")}
      ${(() => {
        const defs = doc.benchmarks.filter((def) => models.some((model) => model.benchmarks.some((item) => item.id === def.id && item.reported_by === "independent")));
        if (!defs.length) return "";
        return `<tr class="group"><th scope="rowgroup" colspan="${span}">${T("独立数据（开放许可，来源见各项说明）")}</th></tr>` + defs.map((def) => `<tr><th scope="row">${esc(def.name.replace(/ \(.*\)$/, ""))}<small>${esc(loc(def.description))}</small></th>${cells((model) => { const hit = model.benchmarks.find((item) => item.id === def.id && item.reported_by === "independent"); return hit ? `<b>${fixed(hit.score)}${def.unit === "%" ? "%" : ""}</b>${hit.setting ? `<small>${T("{setting} 档", { setting: esc(hit.setting) })}</small>` : ""}` : `<span class="none" aria-label="${T("没有实测")}">—</span>`; }, "num")}</tr>`).join("");
      })()}
      <tr class="group"><th scope="rowgroup" colspan="${span}">${T("规格")}</th></tr>
      <tr><th scope="row">API ID</th>${cells((model) => `<code class="api-id">${esc(model.id)}</code>`)}</tr>
      <tr><th scope="row">${T("状态")}</th>${cells((model) => esc(STATUS[model.status] || model.status))}</tr>
      <tr><th scope="row">${T("上下文")}</th>${cells((model) => tokens(model.context), "num")}</tr>
      <tr><th scope="row">${T("最大输出")}</th>${cells((model) => tokens(model.max_output), "num")}</tr>
      <tr><th scope="row">${T("输入")}</th>${cells((model) => list(model.inputs, MODALITY))}</tr>
      <tr><th scope="row">${T("接口特性")}</th>${cells((model) => list(model.features, FEATURE))}</tr>
      <tr><th scope="row">${T("权重")}</th>${cells((model) => esc(WEIGHTS[model.weights] || model.weights))}</tr>
      <tr class="group"><th scope="rowgroup" colspan="${span}">${T("价格（每百万 tokens，首档）")}</th></tr>
      <tr><th scope="row">${T("输入")}</th>${cells((model) => (model.price ? rate(model.price.tiers[0].input, model.price.currency) : T("未收录")), "num")}</tr>
      <tr><th scope="row">${T("输出")}</th>${cells((model) => (model.price ? rate(model.price.tiers[0].output, model.price.currency) : T("未收录")), "num")}</tr>
      <tr><th scope="row">${T("参考用量每月")}</th>${cells((model) => { const cost = E.estimateCost(model, doc.reference_workload, doc.today); return cost ? money(cost.monthly_usd) : T("未收录"); }, "num")}</tr>
      <tr class="group"><th scope="rowgroup" colspan="${span}">${T("数据")}</th></tr>
      <tr><th scope="row">${T("最近核验")}</th>${cells((model) => `<span class="${model.fresh === "stale" ? "stale" : ""}">${esc(model.verified || T("未核验"))}</span>`)}</tr>
    </tbody></table></div>`;
  }

  /* ---- Boot ------------------------------------------------------------- */
  const targets = {
    home: () => bind($("#desk-form"), async () => { await renderDesk($("#desk-form"), $("#answer")); invite($("#answer")); }),
    cost: () => bind($("#cost-form"), async () => { await renderCost($("#cost-form"), $("#cost-output")); invite($("#cost-output")); }),
    team: () => bind($("#team-form"), async () => { await renderTeam($("#team-form"), $("#team-output")); invite($("#team-output")); }),
    route: () => bind($("#route-form"), async () => { await renderRoute($("#route-form"), $("#route-output")); invite($("#route-output")); }),
    watch: () => bind($("#watch-form"), async () => { await renderReview($("#watch-form"), $("#watch-output")); invite($("#watch-output")); }),
    lifecycle: () => {
      const form = $("#check-form");
      restore(form);
      const check = async () => { await renderCheck(form, $("#check-output")); invite($("#check-output")); };
      form.addEventListener("submit", (event) => { event.preventDefault(); check(); syncUrl(form); });
      return form.elements.model.value ? check() : null;
    },
    compare: () => renderCompare($("#compare-root")),
    model: () => renderMigration($("#migration-brief")),
  };
  // A model page needs the catalog only when the model is leaving.
  if (!E || !targets[page] || (page === "model" && !$("#migration-brief"))) return;
  // The static site loads the whole catalog; the service sends the vocabulary and no models.
  getJson(remote ? `${base}/web/meta` : body.dataset.catalog)
    .then(async (data) => {
      doc = remote ? { ...data, models: [] } : data;
      dims = Object.fromEntries(doc.dimensions.map((item) => [item.id, loc(item.label)]));
      bases = Object.fromEntries(doc.bases.map((item) => [item.id, BASIS[item.id] || loc(item.label)]));
      await targets[page]();
      window.dispatchEvent(new Event("llmhub:rendered"));
    })
    .catch(() => {
      const note = document.createElement("p");
      note.className = "notice";
      note.textContent = T("目录数据没有加载成功，页面显示的是不含实时计算的版本。刷新页面再试。");
      $("main").prepend(note);
    });
})();
