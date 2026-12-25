/* Interactive pages: decision desk, cost table, agent team, lifecycle check, compare.
   Everything is computed in the browser by engine.js over one catalog document, so the
   pages behave the same on the live service and on the static site. */
(() => {
  "use strict";

  const E = window.LLMHubEngine;
  const body = document.body;
  const base = body.dataset.base || "";
  const page = body.dataset.page;
  const isStatic = body.hasAttribute("data-static");
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const href = (path) => base + path + (isStatic && !path.includes(".") ? "/" : "");
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const MODALITY = { text: "文本", image: "图片", audio: "音频", video: "视频", file: "文件" };
  const FEATURE = { tool_calling: "工具调用", structured_output: "结构化输出", streaming: "流式输出", batch: "批处理", prompt_caching: "提示缓存", fine_tuning: "微调" };
  const WEIGHTS = { open: "开放权重", restricted: "受限开放", closed: "仅 API", unknown: "未说明" };
  const STATUS = { announced: "已公布", preview: "预览", active: "可用", legacy: "旧版", deprecated: "已废弃", retired: "已下线", unknown: "待确认" };
  const SYMBOL = { USD: "$", CNY: "¥", EUR: "€" };

  let doc = null;
  let dims = {};
  let bases = {};

  function tokens(value) {
    if (!value) return "未收录";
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
  const bySlug = (slug) => doc.models.find((model) => model.slug === slug);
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
    if (low) parts.push(`单次输入超过 ${tokens(low)} 的档位`);
    if (high) parts.push(`单次输入不超过 ${tokens(high)} 的档位`);
    if (rules.effective_until) parts.push(`${rules.effective_until} 前有效的价格`);
    if (rules.effective_from) parts.push(`${rules.effective_from} 起的价格`);
    if (rules.window) parts.push("非高峰时段");
    return parts.join("，") || (model.price.tiers.length > 1 ? "标准档" : "统一价");
  }
  function measured(model) {
    return model.benchmarks.filter((item) => item.reported_by === "independent" && item.id !== doc.general_index);
  }
  function indexFact(model) {
    if (model.index == null) return '<div><dt>独立能力指数</dt><dd><span class="muted">还没有实测</span></dd></div>';
    const board = doc.models.filter((item) => !item.archived && item.index != null).sort((a, b) => b.index - a.index);
    const place = board.findIndex((item) => item.slug === model.slug) + 1;
    const extra = measured(model).map((item) => `${esc(item.name.replace(/ \(.*\)$/, ""))} ${fixed(item.score)}%`).join(" · ");
    return `<div><dt>独立能力指数</dt><dd><b>${fixed(model.index)}</b>${place ? `<small>在 ${board.length} 个有实测的在售模型中排第 ${place}。<a href="https://epoch.ai/eci" target="_blank" rel="noopener noreferrer">Epoch Capabilities Index</a></small>` : ""}${extra ? `<small>${extra}</small>` : ""}</dd></div>`;
  }
  const listOf = (text) => [...new Set(text.split(/[\n,，;；]+/).map((item) => item.trim()).filter(Boolean))];
  const reasons = (list) => list.map((reason) => doc.texts.reasons[reason.code].zh.replace(/\{(\w+)\}/g, (_, key) => reason[key]));
  const notes = (cost) => (cost ? cost.notes.map((note) => doc.texts.cost_notes[note].zh) : []);

  function claims(matched, withSummary) {
    if (!matched.length) return "";
    return `<ul class="${withSummary ? "evidence evidence-compact" : "claims"}">${matched
      .map((claim) =>
        withSummary
          ? `<li><p class="evidence-what">${mark(claim.basis)}<b>${esc(dims[claim.dimension])}</b><span>${esc(bases[claim.basis])}</span></p><p class="evidence-why">${esc(claim.summary.zh)}</p>${claim.evidence_url ? `<a class="evidence-source" href="${esc(claim.evidence_url)}" target="_blank" rel="noopener noreferrer">${esc(claim.basis === "rule_derived" ? "所依据的规格来源" : claim.source_name)}</a>` : ""}</li>`
          : `<li>${mark(claim.basis)}<span>${esc(dims[claim.dimension])}</span></li>`
      )
      .join("")}</ul>`;
  }
  function costText(cost, reference) {
    if (!cost) return "价格未收录";
    const scope = reference ? "按参考用量" : "按你的用量";
    const native = cost.currency === "USD" ? "" : `（${money(cost.monthly, cost.currency)}）`;
    return `${scope}约 <b>${money(cost.monthly_usd)}</b> / 月${native}`;
  }
  function entryLine(entry, label) {
    return `<li><span class="side-label">${esc(label)}</span><a href="${href(`/models/${entry.slug}`)}">${esc(entry.name)}</a><span class="muted">${esc(entry.provider_name)}${entry.cost ? ` · ${money(entry.cost.monthly_usd)} / 月` : ""}</span></li>`;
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
          ? `识别为：${read.map((id) => dims[id]).join("、")}。不对的话，直接点下面的选项。`
          : "没有从这句话里识别出明确的要求，直接点下面的选项。";
    }
    return doc.dimensions.map((item) => item.id).filter((id) => ticked.includes(id) || read.includes(id));
  }

  // How a candidate differs from the pick, in the terms the rule uses.
  function versus(pick, entry) {
    const parts = [];
    if (entry.matched.length < pick.matched.length) parts.push(`有证据的要求更少（${entry.matched.length}/${pick.matched.length}）`);
    else if (entry.evidence_weight !== pick.evidence_weight) parts.push(entry.evidence_weight > pick.evidence_weight ? "证据更强" : "证据更弱");
    else if (entry.index != null && pick.index != null && entry.index !== pick.index) parts.push(`证据相同，指数${entry.index > pick.index ? "高" : "低"} ${fixed(Math.abs(entry.index - pick.index))}`);
    else parts.push("证据相同");
    const mine = pick.cost && pick.cost.monthly_usd;
    const theirs = entry.cost && entry.cost.monthly_usd;
    if (theirs == null) parts.push("没有价格记录");
    else if (mine != null && mine > 0 && theirs !== mine) {
      const ratio = theirs / mine;
      parts.push(ratio >= 1.5 ? `贵 ${fixed(ratio)} 倍` : ratio > 1 ? `贵 ${Math.round((ratio - 1) * 100)}%` : `便宜 ${Math.round((1 - ratio) * 100)}%`);
    } else if (mine != null && theirs === mine) parts.push("价格相同");
    return parts.join("，");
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

  function renderDesk(form, output) {
    const state = deskState(form);
    const priority = doc.priorities.find((item) => item.id === state.priority);
    $("#priority-rule").textContent = priority.rule.zh;
    const decision = E.decide(doc.models, state.wanted, doc.today, state.priority, state.constraints, state.workload);
    const title = state.wanted.length ? state.wanted.map((id) => dims[id]).join(" + ") : "综合能力";
    if (!decision.pick) {
      output.innerHTML = `<header class="section-head"><h2>${esc(title)}</h2><p>${esc(reasons(decision.reasons).join(""))}</p></header><div class="empty"><h3>换个条件再试</h3><p>去掉一项长处，或放宽上下文、开放权重、看图这些约束。</p></div>`;
      return;
    }
    const pick = decision.pick;
    const model = bySlug(pick.slug);
    const why = reasons(decision.reasons);
    const side = [];
    if (decision.alternatives.cheaper) side.push(entryLine(decision.alternatives.cheaper, "更便宜"));
    if (decision.alternatives.stronger) side.push(entryLine(decision.alternatives.stronger, "证据更强"));
    const fallbacks = decision.fallbacks.map((entry, order) => entryLine(entry, `备用 ${order + 1}`));
    const ranked = decision.ranking.slice(0, 8);
    output.innerHTML = `
      <header class="section-head"><h2>${esc(title)}</h2><p>${esc(priority.label.zh)}：${esc(priority.rule.zh)}在 ${decision.considered} 个有证据的模型里选出。</p></header>
      <div class="answer">
        <div class="answer-main">
          <p class="row-provider">${logo(model)}${esc(model.provider_name)}</p>
          <h3 class="answer-name"><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></h3>
          <p class="answer-summary">${esc(model.summary.zh)}</p>
          <p class="answer-id"><code class="api-id api-id-large">${esc(model.id)}</code><button class="copy" type="button" data-copy="${esc(model.id)}">复制 API ID</button><button class="pick" type="button" data-compare="${esc(model.slug)}" data-name="${esc(model.name)}" aria-pressed="false">对比</button></p>
          <ul class="answer-why">${why.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
          ${claims(pick.matched, true)}
        </div>
        <aside class="answer-side">
          <dl class="answer-facts">
            <div><dt>成本</dt><dd>${costText(pick.cost, decision.workload_is_reference)}${notes(pick.cost).map((line) => `<small>${esc(line)}</small>`).join("")}</dd></div>
            ${indexFact(model)}
            <div><dt>上下文</dt><dd>${tokens(model.context)}${model.context ? " tokens" : ""}</dd></div>
            <div><dt>单价</dt><dd>${model.price ? `${rate(model.price.tiers[0].input, model.price.currency)} 入 · ${rate(model.price.tiers[0].output, model.price.currency)} 出<small>每百万 tokens，首档</small>` : "未收录"}</dd></div>
          </dl>
          ${side.length ? `<h4>换个取舍</h4><ul class="side-list">${side.join("")}</ul>` : ""}
          ${fallbacks.length ? `<h4>它不可用时</h4><ul class="side-list">${fallbacks.join("")}</ul><p class="source-note">备用模型来自其他厂商，避免同一家故障时一起失效。</p>` : ""}
        </aside>
      </div>
      <h3 class="list-title">全部候选</h3>
      <ol class="ledger">${ranked.map((entry, order) => rowHtml(bySlug(entry.slug), entry.matched, order + 1, state.workload, order ? versus(pick, entry) : "首选")).join("")}</ol>`;
    window.dispatchEvent(new Event("llmhub:rendered"));
  }

  function rowHtml(model, matched, order, workload, compared) {
    const cost = E.estimateCost(model, workload || doc.reference_workload, doc.today);
    const shown = matched.length ? matched : Object.values(E.bestClaims(model)).slice(0, 6);
    return `<li class="row">${order ? `<span class="row-rank">${order}</span>` : ""}
      <div class="row-main"><p class="row-provider">${logo(model)}${esc(model.provider_name)}</p><h3><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></h3><p class="row-summary">${esc(model.summary.zh)}</p><code class="api-id">${esc(model.id)}</code>${compared ? `<p class="row-versus">${compared === "首选" ? "首选" : `和首选比：${esc(compared)}`}</p>` : ""}</div>
      <div class="row-claims">${claims(shown, false)}</div>
      <dl class="row-specs"><div><dt>能力指数</dt><dd>${model.index == null ? '<span class="muted">未实测</span>' : fixed(model.index)}</dd></div><div><dt>${workload ? "你的用量" : "参考用量"}</dt><dd>${cost ? `${money(cost.monthly_usd)} / 月` : '<span class="muted">价格未收录</span>'}</dd></div></dl>
      <button class="pick" type="button" data-compare="${esc(model.slug)}" data-name="${esc(model.name)}" aria-pressed="false">对比</button></li>`;
  }

  function syncUrl(form) {
    const query = new URLSearchParams();
    for (const [key, value] of new FormData(form)) if (value !== "" && !(key === "priority" && value === "balanced")) query.append(key, value);
    // A box that starts ticked and was cleared is recorded, so a reload does not tick it again.
    for (const element of form.elements) {
      if (element.type === "checkbox" && element.defaultChecked && !query.has(element.name)) query.append(element.name, "off");
    }
    history.replaceState(null, "", `${location.pathname}${query.size ? `?${query}` : ""}`);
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
  function bind(form, render) {
    restore(form);
    const update = () => { render(); syncUrl(form); };
    form.addEventListener("input", update);
    form.addEventListener("submit", (event) => { event.preventDefault(); update(); });
    render();
  }

  /* ---- Cost table ------------------------------------------------------- */
  function renderCost(form, output) {
    const workload = {
      input_tokens: number(form, "input_tokens") ?? 0,
      output_tokens: number(form, "output_tokens") ?? 0,
      requests: number(form, "requests") || 1,
      cached_fraction: Math.min((number(form, "cached") || 0) / 100, 1),
    };
    const wanted = form.elements.strength.value ? [form.elements.strength.value] : [];
    const rows = E.costTable(doc.models, workload, doc.today, wanted);
    if (!rows.length) {
      output.innerHTML = '<div class="empty"><h3>没有可比价的模型</h3><p>换一项长处，或清空筛选。</p></div>';
      return;
    }
    const top = rows[rows.length - 1].cost.monthly_usd || 1;
    output.innerHTML = `<header class="section-head"><h2>${rows.length} 个模型，从便宜到贵</h2><p>每月 ${workload.requests.toLocaleString("en-US")} 次请求，每次输入 ${workload.input_tokens.toLocaleString("en-US")}、输出 ${workload.output_tokens.toLocaleString("en-US")} tokens。人民币价格按 1 美元 = 7 元的固定参考汇率折算，只用于并排比较。</p></header>
      <div class="table-scroll"><table class="cost"><thead><tr><th scope="col">模型</th><th scope="col">每月</th><th scope="col"><span class="visually-hidden">相对成本</span></th><th scope="col">每次请求</th><th scope="col">适用档位与说明</th></tr></thead><tbody>${rows
        .map(
          ({ model, cost }) => `<tr><th scope="row"><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a><small>${esc(model.provider_name)} · <code>${esc(model.id)}</code></small></th>
            <td class="num"><b>${money(cost.monthly_usd)}</b>${cost.currency === "USD" ? "" : `<small>${money(cost.monthly, cost.currency)}</small>`}</td>
            <td class="bar-cell"><meter min="0" max="${top}" value="${cost.monthly_usd}">${money(cost.monthly_usd)}</meter></td>
            <td class="num">${money(cost.per_request, cost.currency)}</td>
            <td>${esc(tierLabel(model, cost))}${notes(cost).filter((line) => model.price.tiers.length > 1 || !line.includes("分档")).map((line) => `<small>${esc(line)}</small>`).join("")}</td></tr>`
        )
        .join("")}</tbody></table></div>`;
  }

  /* ---- Agent team ------------------------------------------------------- */
  function renderTeam(form, output) {
    const chosen = $$('input[name="role"]:checked', form).map((input) => input.value);
    const roles = doc.roles.filter((role) => chosen.includes(role.id));
    if (!roles.length) {
      output.innerHTML = '<div class="empty"><h3>先选至少一个角色</h3><p>勾选队伍里实际存在的角色。</p></div>';
      return;
    }
    const pool = listOf(form.elements.models.value);
    const only = pool.length ? E.resolveSlugs(doc.models, pool) : null;
    const missing = pool.filter((id) => !E.resolve(doc.models, id));
    const constraints = { open_weights: form.elements.open_weights.checked ? true : null, only };
    const plan = E.planTeam(doc.models, roles, doc.today, constraints, null, form.elements.priority.value || null);
    const routing = { source: "LLM Hub", generated: doc.today, routes: {} };
    const rows = plan.map(({ role, decision }) => {
      const info = doc.roles.find((item) => item.id === role);
      const priority = doc.priorities.find((item) => item.id === decision.priority);
      if (!decision.pick) return `<tr><th scope="row">${esc(info.label.zh)}<small>${esc(info.description.zh)}</small></th><td colspan="3">${esc(reasons(decision.reasons).join(""))}</td></tr>`;
      routing.routes[role] = { model: decision.pick.id, provider: decision.pick.provider, fallbacks: decision.fallbacks.map((item) => ({ model: item.id, provider: item.provider })) };
      return `<tr><th scope="row">${esc(info.label.zh)}<small>${esc(info.description.zh)}</small><small>需要：${info.strengths.map((id) => esc(dims[id])).join("、")}</small></th>
        <td><a class="team-pick" href="${href(`/models/${decision.pick.slug}`)}">${esc(decision.pick.name)}</a><small>${esc(decision.pick.provider_name)} · <code>${esc(decision.pick.id)}</code></small>${claims(decision.pick.matched, false)}</td>
        <td>${esc(priority.label.zh)}<small>${esc(reasons(decision.reasons).join(""))}</small></td>
        <td>${decision.fallbacks.length ? decision.fallbacks.map((item) => `<a href="${href(`/models/${item.slug}`)}">${esc(item.name)}</a><small>${esc(item.provider_name)}</small>`).join("") : '<span class="muted">没有其他厂商的候选</span>'}</td></tr>`;
    });
    const json = JSON.stringify(routing, null, 2);
    output.innerHTML = `${missing.length ? `<p class="notice">目录里没有找到：${missing.map(esc).join("、")}。其余 ${only.length} 个模型参与配置。</p>` : ""}<header class="section-head"><h2>${roles.length} 个角色的配置</h2><p>每个角色单独决策。备用模型优先取其他厂商里同样符合要求的${only ? "；只在你给的模型里选" : ""}。</p></header>
      <div class="table-scroll"><table class="reference team"><thead><tr><th scope="col">角色</th><th scope="col">用这个模型</th><th scope="col">为什么</th><th scope="col">不可用时</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>
      <header class="section-head section-head-gap"><h2>路由表</h2><p>角色到模型的映射，带备用顺序。可以直接放进你的智能体框架配置。</p></header>
      <figure class="snippet-wide"><pre><code>${esc(json)}</code></pre><button class="copy" type="button" data-copy="${esc(json)}">复制 JSON</button></figure>`;
  }

  /* ---- Route: order the caller's own models ----------------------------- */
  function renderRoute(form, output) {
    const text = doc.texts.route;
    const ids = listOf(form.elements.models.value);
    const priority = doc.priorities.find((item) => item.id === (form.elements.priority.value || "balanced"));
    $("#priority-rule").textContent = priority.rule.zh;
    if (!ids.length) {
      output.innerHTML = '<div class="empty"><h3>先贴入你能用的模型</h3><p>每行一个模型 ID。</p></div>';
      return;
    }
    const wanted = wantedFrom(form);
    const constraints = {
      min_context: Number(form.elements.min_context.value) || null,
      inputs: form.elements.vision.checked ? ["image"] : [],
    };
    const result = E.route(doc.models, ids, wanted, doc.today, priority.id, constraints, null, form.elements.diversify.checked);
    const excluded = result.excluded.length
      ? `<header class="section-head section-head-gap"><h2>没有排进来的</h2><p>这些不会出现在路由里。</p></header><ul class="side-list excluded">${result.excluded
          .map((item) => {
            const why = text.excluded[item.reason].zh.replace("{unmet}", (item.unmet || []).map((name) => text.constraints[name].zh).join("、"));
            const next = item.reason === "retired" && item.replaced_by ? ` 官方建议改用 <code>${esc(item.replaced_by)}</code>。` : "";
            return `<li><span class="side-label"><code>${esc(item.query)}</code></span><span>${item.model ? `<a href="${href(`/models/${item.model.slug}`)}">${esc(item.model.name)}</a>：` : ""}${esc(why)}${next}</span></li>`;
          })
          .join("")}</ul>`
      : "";
    if (!result.primary) {
      output.innerHTML = `<div class="empty"><h3>清单里没有可用的模型</h3><p>${esc(reasons(result.reasons).join(""))}</p></div>${excluded}`;
      return;
    }
    const steps = [result.primary, ...result.fallbacks];
    const warnings = result.warnings
      .map((item) => {
        const add = result.suggestion ? ` 可以加一个其他厂商的，例如 <a href="${href(`/models/${result.suggestion.slug}`)}">${esc(result.suggestion.name)}</a>（<code>${esc(result.suggestion.id)}</code>）。` : "";
        return `<p class="notice">${esc(text.warnings[item.code].zh)}${add}</p>`;
      })
      .join("");
    const rows = steps
      .map((step, order) => {
        const model = bySlug(step.slug);
        const flags = step.flags.map((flag) => `<small>${esc(text.flags[flag].zh)}${flag === "deprecated" && step.retires ? ` ${esc(step.retires)} 下线。` : ""}</small>`).join("");
        return `<tr><th scope="row">${order ? `备用 ${order}` : "<b>首选</b>"}</th>
          <td><a class="team-pick" href="${href(`/models/${step.slug}`)}">${esc(step.name)}</a><small>${esc(step.provider_name)} · <code>${esc(step.query)}</code></small>${claims(step.matched, false)}${flags}</td>
          <td class="num">${model.index == null ? '<span class="muted">未实测</span>' : fixed(model.index)}</td>
          <td class="num">${step.cost ? `${money(step.cost.monthly_usd)} / 月` : '<span class="muted">价格未收录</span>'}</td></tr>`;
      })
      .join("");
    const routing = { source: "LLM Hub", generated: doc.today, primary: result.primary.query, fallbacks: result.fallbacks.map((step) => step.query) };
    const json = JSON.stringify(routing, null, 2);
    output.innerHTML = `${warnings}<header class="section-head"><h2>先用 ${esc(result.primary.name)}</h2><p>${esc(priority.label.zh)}：${esc(reasons(result.reasons).join(""))}${form.elements.diversify.checked ? "每一步回退尽量换一家厂商，已废弃的排在最后。" : "已废弃的排在最后。"}</p></header>
      <div class="table-scroll"><table class="reference team"><thead><tr><th scope="col">顺序</th><th scope="col">模型</th><th scope="col">能力指数</th><th scope="col">参考用量</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${excluded}
      <header class="section-head section-head-gap"><h2>路由配置</h2><p>沿用你自己的写法，可以直接放进网关或路由器的主备配置。</p></header>
      <figure class="snippet-wide"><pre><code>${esc(json)}</code></pre><button class="copy" type="button" data-copy="${esc(json)}">复制 JSON</button></figure>`;
  }

  /* ---- Lifecycle check -------------------------------------------------- */
  function renderCheck(form, output) {
    const query = form.elements.model.value.trim();
    if (!query) { output.innerHTML = ""; return; }
    const result = E.check(doc.models, query, doc.today);
    const message = doc.texts.verdicts[result.verdict]?.zh || STATUS[result.verdict] || result.verdict;
    if (!result.found) {
      output.innerHTML = `<div class="verdict verdict-unknown"><h2>${esc(message)}</h2><p>没有找到「${esc(query)}」。检查拼写，或到<a href="${href("/models")}">模型目录</a>里找。它也可能是还没收录的新模型。</p></div>`;
      return;
    }
    const lines = [];
    if (result.retires) lines.push(result.days_left >= 0 ? `${esc(result.retires)} 下线，还剩 ${result.days_left} 天。` : `已于 ${esc(result.retires)} 下线。`);
    if (result.replacement) lines.push(`官方建议改用 <a href="${href(`/models/${result.replacement.slug}`)}">${esc(result.replacement.name)}</a>（<code>${esc(result.replacement.id)}</code>）。`);
    else if (result.replaced_by) lines.push(`官方建议改用 <code>${esc(result.replaced_by)}</code>（目录里还没有这个型号）。`);
    const alt = result.alternatives && result.alternatives.pick;
    if (alt) lines.push(`按同样的长处在当前模型里选，会是 <a href="${href(`/models/${alt.slug}`)}">${esc(alt.name)}</a>${result.alternatives.fallbacks.length ? `，备用 ${result.alternatives.fallbacks.map((item) => esc(item.name)).join("、")}` : ""}。`);
    output.innerHTML = `<div class="verdict verdict-${esc(result.verdict)}"><p class="row-provider">${esc(result.model.provider_name)} · <code>${esc(result.model.id)}</code></p><h2><a href="${href(`/models/${result.model.slug}`)}">${esc(result.model.name)}</a>：${esc(message)}</h2>${lines.map((line) => `<p>${line}</p>`).join("")}</div>`;
  }

  /* ---- Compare ---------------------------------------------------------- */
  function renderCompare(root) {
    const slugs = (new URLSearchParams(location.search).get("models") || "").split(",").filter(Boolean).slice(0, 4);
    const select = $("#compare-add");
    if (select) {
      select.innerHTML = '<option value="">选择一个模型</option>' + doc.models.filter((model) => !model.archived).map((model) => `<option value="${esc(model.slug)}">${esc(model.provider_name)} · ${esc(model.name)}</option>`).join("");
    }
    const models = slugs.map((slug) => E.resolve(doc.models, slug)).filter(Boolean);
    const field = $("#compare-models");
    if (field) field.value = models.map((model) => model.slug).join(",");
    const selected = $("#compare-selected");
    if (selected) selected.innerHTML = models.map((model) => `<li data-slug="${esc(model.slug)}">${esc(model.name)}<button type="button" class="link" data-remove="${esc(model.slug)}" aria-label="移除 ${esc(model.name)}">移除</button></li>`).join("");
    if (models.length < 2) return;
    const best = models.map((model) => E.bestClaims(model));
    const rowsFor = doc.dimensions.filter((dimension) => best.some((claimsOf) => claimsOf[dimension.id]));
    const span = models.length + 1;
    const cells = (fn, cls = "") => models.map((model, order) => `<td${cls ? ` class="${cls}"` : ""}>${fn(model, order)}</td>`).join("");
    const list = (values, labels) => (values && values.length ? values.map((value) => esc(labels[value] || value)).join("、") : "未收录");
    root.innerHTML = `<div class="compare-scroll"><table class="compare"><thead><tr><td></td>${models.map((model) => `<th scope="col"><span>${esc(model.provider_name)}</span><a href="${href(`/models/${model.slug}`)}">${esc(model.name)}</a></th>`).join("")}</tr></thead><tbody>
      <tr class="group"><th scope="rowgroup" colspan="${span}">长处</th></tr>
      ${rowsFor.map((dimension) => `<tr><th scope="row">${esc(dimension.label.zh)}</th>${cells((_, order) => { const claim = best[order][dimension.id]; return claim ? `<p class="cell-basis">${mark(claim.basis)}${esc(bases[claim.basis])}</p><p class="cell-why">${esc(claim.summary.zh)}</p>` : '<span class="none" aria-label="没有证据">—</span>'; })}</tr>`).join("")}
      ${(() => {
        const defs = doc.benchmarks.filter((def) => models.some((model) => model.benchmarks.some((item) => item.id === def.id && item.reported_by === "independent")));
        if (!defs.length) return "";
        return `<tr class="group"><th scope="rowgroup" colspan="${span}">独立实测（Epoch AI，CC BY 4.0）</th></tr>` + defs.map((def) => `<tr><th scope="row">${esc(def.name.replace(/ \(.*\)$/, ""))}<small>${esc(def.description.zh)}</small></th>${cells((model) => { const hit = model.benchmarks.find((item) => item.id === def.id && item.reported_by === "independent"); return hit ? `<b>${fixed(hit.score)}${def.unit === "%" ? "%" : ""}</b>${hit.setting ? `<small>${esc(hit.setting)} 档</small>` : ""}` : '<span class="none" aria-label="没有实测">—</span>'; }, "num")}</tr>`).join("");
      })()}
      <tr class="group"><th scope="rowgroup" colspan="${span}">规格</th></tr>
      <tr><th scope="row">API ID</th>${cells((model) => `<code class="api-id">${esc(model.id)}</code>`)}</tr>
      <tr><th scope="row">状态</th>${cells((model) => esc(STATUS[model.status] || model.status))}</tr>
      <tr><th scope="row">上下文</th>${cells((model) => tokens(model.context), "num")}</tr>
      <tr><th scope="row">最大输出</th>${cells((model) => tokens(model.max_output), "num")}</tr>
      <tr><th scope="row">输入</th>${cells((model) => list(model.inputs, MODALITY))}</tr>
      <tr><th scope="row">接口特性</th>${cells((model) => list(model.features, FEATURE))}</tr>
      <tr><th scope="row">权重</th>${cells((model) => esc(WEIGHTS[model.weights] || model.weights))}</tr>
      <tr class="group"><th scope="rowgroup" colspan="${span}">价格（每百万 tokens，首档）</th></tr>
      <tr><th scope="row">输入</th>${cells((model) => (model.price ? rate(model.price.tiers[0].input, model.price.currency) : "未收录"), "num")}</tr>
      <tr><th scope="row">输出</th>${cells((model) => (model.price ? rate(model.price.tiers[0].output, model.price.currency) : "未收录"), "num")}</tr>
      <tr><th scope="row">参考用量每月</th>${cells((model) => { const cost = E.estimateCost(model, doc.reference_workload, doc.today); return cost ? money(cost.monthly_usd) : "未收录"; }, "num")}</tr>
      <tr class="group"><th scope="rowgroup" colspan="${span}">数据</th></tr>
      <tr><th scope="row">最近核验</th>${cells((model) => `<span class="${model.fresh === "stale" ? "stale" : ""}">${esc(model.verified || "未核验")}</span>`)}</tr>
    </tbody></table></div>`;
  }

  /* ---- Boot ------------------------------------------------------------- */
  const targets = {
    home: () => bind($("#desk-form"), () => renderDesk($("#desk-form"), $("#answer"))),
    cost: () => bind($("#cost-form"), () => renderCost($("#cost-form"), $("#cost-output"))),
    team: () => bind($("#team-form"), () => renderTeam($("#team-form"), $("#team-output"))),
    route: () => bind($("#route-form"), () => renderRoute($("#route-form"), $("#route-output"))),
    lifecycle: () => {
      const form = $("#check-form");
      restore(form);
      form.addEventListener("submit", (event) => { event.preventDefault(); renderCheck(form, $("#check-output")); syncUrl(form); });
      if (form.elements.model.value) renderCheck(form, $("#check-output"));
    },
    compare: () => renderCompare($("#compare-root")),
  };
  if (!E || !targets[page]) return;
  fetch(body.dataset.catalog, { headers: { Accept: "application/json" } })
    .then((response) => { if (!response.ok) throw new Error(String(response.status)); return response.json(); })
    .then((data) => {
      doc = data;
      dims = Object.fromEntries(doc.dimensions.map((item) => [item.id, item.label.zh]));
      bases = Object.fromEntries(doc.bases.map((item) => [item.id, item.label.zh]));
      targets[page]();
      window.dispatchEvent(new Event("llmhub:rendered"));
    })
    .catch(() => {
      const note = document.createElement("p");
      note.className = "notice";
      note.textContent = "目录数据没有加载成功，页面显示的是不含实时计算的版本。刷新页面再试。";
      $("main").prepend(note);
    });
})();
