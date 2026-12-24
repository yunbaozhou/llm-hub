(() => {
  "use strict";

  const state = { provider: "", cursor: null, loading: false, models: [], providers: [], abortController: null };
  const $ = (selector) => document.querySelector(selector);
  const elements = {
    results: $("#catalog-results"), count: $("#results-count"), empty: $("#empty-state"), error: $("#error-state"),
    errorMessage: $("#error-message"), loadMore: $("#load-more"), search: $("#search-input"), sort: $("#sort-select"),
    provider: $("#provider-select"), after: $("#released-after"), before: $("#released-before"), filters: $("#filter-panel"),
    filterTrigger: $("#filter-trigger"), filterCount: $("#filter-count"), activeFilters: $("#active-filters"), scrim: $("#mobile-scrim"),
    dialog: $("#model-dialog"), detailContent: $("#detail-content"), detailTitle: $("#detail-title"), detailProvider: $("#detail-provider"),
  };

  const capabilityLabels = { reasoning: "推理", multilingual: "多语言" };
  const featureLabels = { tool_calling: "工具调用", structured_output: "结构化输出", streaming: "流式输出", batch: "批处理", prompt_caching: "提示缓存", fine_tuning: "微调" };
  const modalityLabels = { text: "文本", image: "图像", audio: "音频", video: "视频", file: "文件" };
  const weightLabels = { open: "开放", restricted: "受限", closed: "关闭", unknown: "未知" };
  const statusLabels = { announced: "已公布", preview: "预览", active: "正常可用", legacy: "旧版", deprecated: "已废弃", retired: "已下线", unknown: "待确认" };

  function selectedValues(name) {
    return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map((item) => item.value);
  }

  function buildQuery(cursor = null) {
    const params = new URLSearchParams({ limit: "20", sort: elements.sort.value });
    const query = elements.search.value.trim();
    if (query) params.set("q", query);
    if (state.provider) params.set("provider", state.provider);
    if (selectedValues("status").length) params.set("status", selectedValues("status").join(","));
    if (selectedValues("capability").length) params.set("capability", selectedValues("capability").join(","));
    if (selectedValues("offering_feature").length) params.set("offering_feature", selectedValues("offering_feature").join(","));
    if (selectedValues("input_modality").length) params.set("input_modality", selectedValues("input_modality").join(","));
    if (selectedValues("weight_access").length) params.set("weight_access", selectedValues("weight_access").join(","));
    if (elements.after.value) params.set("released_after", elements.after.value);
    if (elements.before.value) params.set("released_before", elements.before.value);
    if (cursor) params.set("cursor", cursor);
    return params;
  }

  async function loadModels({ append = false } = {}) {
    if (state.loading) return;
    state.loading = true;
    if (state.abortController) state.abortController.abort();
    state.abortController = new AbortController();
    elements.error.hidden = true;
    elements.empty.hidden = true;
    elements.loadMore.hidden = true;
    if (!append) elements.results.hidden = false;
    elements.results.setAttribute("aria-busy", "true");
    if (!append) renderSkeletons();
    try {
      const response = await fetch(`/v1/model-versions?${buildQuery(append ? state.cursor : null)}`, { signal: state.abortController.signal, headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(await readError(response));
      const payload = await response.json();
      state.models = append ? [...state.models, ...payload.data] : payload.data;
      state.cursor = payload.page.next_cursor;
      renderModels();
      const isEmpty = state.models.length === 0;
      elements.results.hidden = isEmpty;
      elements.count.textContent = `${state.models.length}${payload.page.has_more ? "+" : ""} 个结果`;
      elements.loadMore.hidden = !payload.page.has_more;
      elements.empty.hidden = !isEmpty;
      renderActiveFilters();
      syncUrl();
    } catch (error) {
      if (error.name === "AbortError") return;
      if (!append) {
        elements.results.replaceChildren();
        elements.results.hidden = true;
      }
      elements.errorMessage.textContent = error.message || "请稍后重试。";
      elements.error.hidden = false;
      elements.count.textContent = "读取失败";
    } finally {
      state.loading = false;
      elements.results.setAttribute("aria-busy", "false");
    }
  }

  function renderSkeletons() { elements.results.innerHTML = '<div class="model-skeleton"></div>'.repeat(4); }
  function renderModels() { elements.results.replaceChildren(...state.models.map(modelRow)); }

  function modelRow(model) {
    const row = document.createElement("article");
    row.className = "model-row";
    const offering = model.offerings[0];
    const additionalChannels = Math.max(0, model.offerings.length - 1);
    const tags = summaryTags(model).slice(0, 3).map((item) => `<span class="tag">${escapeHtml(item)}</span>`).join("");
    row.innerHTML = `
      <div class="model-row-content">
        <span class="model-identity">
          <span class="provider-line"><a class="provider-row-link" href="/providers/${encodeURIComponent(model.provider.slug)}"><span class="provider-inline-logo" aria-hidden="true"><span>${escapeHtml(initials(model.provider.name))}</span><img alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" hidden></span>${escapeHtml(model.provider.name)}<span aria-hidden="true">↗</span></a><span class="provider-family"> / ${escapeHtml(model.family.name)}</span></span>
          <strong class="model-name">${escapeHtml(model.display_name)}</strong>
          <span class="model-offering-summary"><code class="model-id">${escapeHtml(offering ? offering.api_model_id : "无公开 API ID")}</code>${additionalChannels ? `<span>另有 ${additionalChannels} 个渠道</span>` : ""}</span>
        </span>
        <span class="capability-cell"><span class="cell-label">能力</span><span class="capability-list">${tags}</span></span>
        <span class="context-cell"><span class="cell-label">上下文</span><span class="context-value">${model.limits.context_window ? compactNumber(model.limits.context_window) : "未公开"}</span></span>
        <span class="release-cell"><span class="cell-label">发布日期</span><span class="release-value">${formatDate(model.release_date)}</span><span class="status status-${escapeHtml(model.lifecycle.status)}">${escapeHtml(statusLabels[model.lifecycle.status] || model.lifecycle.status)}</span></span>
        <span class="row-arrow" aria-hidden="true">›</span>
      </div>
      <button class="model-open" type="button" aria-label="查看 ${escapeHtml(model.display_name)} 详情"></button>`;
    loadProviderLogo(row, model.provider);
    row.querySelector(".model-open").addEventListener("click", () => showDetail(model.id));
    return row;
  }

  async function loadProviders() {
    try {
      const response = await fetch("/v1/providers?limit=50", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(await readError(response));
      const payload = await response.json();
      state.providers = payload.data;
      $("#provider-count").textContent = payload.data.length;
      elements.provider.replaceChildren(new Option("全部厂商", ""), ...payload.data.map((provider) => new Option(provider.name, provider.slug)));
      elements.provider.value = state.provider;
    } catch (_) {
      $("#provider-count").textContent = "—";
    }
  }

  async function loadHealth() {
    try {
      const response = await fetch("/v1/health");
      if (!response.ok) return;
      const health = await response.json();
      $("#model-count").textContent = health.model_versions;
      $("#verified-date").textContent = formatDate(health.last_verified_at);
    } catch (_) { /* Summary metrics are supplementary. */ }
  }

  function renderActiveFilters() {
    const filters = [];
    const providerName = state.providers.find((item) => item.slug === state.provider)?.name;
    if (providerName) filters.push({ label: providerName, clear: () => { state.provider = ""; elements.provider.value = ""; } });
    selectedValues("status").forEach((value) => filters.push({ label: statusLabels[value] || value, clear: () => { document.querySelector(`input[name="status"][value="${value}"]`).checked = false; } }));
    selectedValues("capability").forEach((value) => filters.push({ label: capabilityLabels[value] || value, clear: () => { document.querySelector(`input[name="capability"][value="${value}"]`).checked = false; } }));
    selectedValues("offering_feature").forEach((value) => filters.push({ label: featureLabels[value] || value, clear: () => { document.querySelector(`input[name="offering_feature"][value="${value}"]`).checked = false; } }));
    selectedValues("input_modality").forEach((value) => filters.push({ label: modalityLabels[value] || value, clear: () => { document.querySelector(`input[name="input_modality"][value="${value}"]`).checked = false; } }));
    selectedValues("weight_access").forEach((value) => filters.push({ label: `权重${weightLabels[value] || value}`, clear: () => { document.querySelector(`input[name="weight_access"][value="${value}"]`).checked = false; } }));
    if (elements.after.value) filters.push({ label: `自 ${elements.after.value}`, clear: () => { elements.after.value = ""; } });
    if (elements.before.value) filters.push({ label: `至 ${elements.before.value}`, clear: () => { elements.before.value = ""; } });
    elements.activeFilters.replaceChildren(...filters.map((filter) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "active-filter";
      button.innerHTML = `${escapeHtml(filter.label)} <span aria-hidden="true">×</span>`;
      button.addEventListener("click", () => { filter.clear(); loadModels(); });
      return button;
    }));
    elements.filterCount.textContent = filters.length;
    elements.filterCount.hidden = filters.length === 0;
  }

  async function showDetail(modelId) {
    elements.detailProvider.textContent = "正在读取";
    elements.detailTitle.textContent = "模型详情";
    elements.detailContent.innerHTML = '<div class="detail-loading"><span></span><span></span><span></span></div>';
    elements.dialog.showModal();
    try {
      const response = await fetch(`/v1/model-versions/${encodeURIComponent(modelId)}`);
      if (!response.ok) throw new Error(await readError(response));
      const model = await response.json();
      elements.detailProvider.innerHTML = `<a href="/providers/${encodeURIComponent(model.provider.slug)}"><span class="provider-inline-logo" aria-hidden="true"><span>${escapeHtml(initials(model.provider.name))}</span><img alt="" decoding="async" referrerpolicy="no-referrer" hidden></span>${escapeHtml(model.provider.name)}</a> / ${escapeHtml(model.family.name)}`;
      loadProviderLogo(elements.detailProvider, model.provider);
      elements.detailTitle.textContent = model.display_name;
      elements.detailContent.innerHTML = detailMarkup(model);
    } catch (error) {
      elements.detailContent.innerHTML = `<div class="state-panel state-error"><h3>详情读取失败</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
  }

  function detailMarkup(model) {
    const capabilities = assessmentMarkup(model.capabilities, capabilityLabels);
    const offerings = offeringsMarkup(model.offerings);
    const sources = uniqueSources(model.evidence).map((item) => `<div class="source-item"><a href="${safeUrl(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.source_name)} ↗</a><div class="source-meta"><span>${escapeHtml(item.fields.join("、"))}</span><span>核验于 ${formatDate(item.verified_at)}</span><span>${escapeHtml(item.confidence)} confidence</span></div></div>`).join("");
    const changes = model.changes.length ? `<ol class="change-list">${model.changes.slice(0, 8).map((change) => `<li><time>${formatDate(change.discovered_at)}</time>${escapeHtml(changeLabel(change.event_type))}</li>`).join("")}</ol>` : '<p class="detail-description">暂无后续变更事件。</p>';
    return `<p class="detail-description">${escapeHtml(model.description || "官方资料尚未提供模型说明。")}</p><section class="detail-section"><h3>模型能力</h3><div class="capability-list">${capabilities || "<span>尚未核验</span>"}</div></section><section class="detail-section"><h3>可用渠道</h3><div class="offering-list">${offerings || "<p>暂无公开调用渠道。</p>"}</div></section><section class="detail-section"><h3>版本信息</h3><dl class="detail-grid"><div><dt>模型类型</dt><dd>${escapeHtml(model.model_type)}</dd></div><div><dt>生命周期</dt><dd>${escapeHtml(statusLabels[model.lifecycle.status] || model.lifecycle.status)}</dd></div><div><dt>发布日期</dt><dd>${formatDate(model.release_date)}</dd></div><div><dt>上下文窗口</dt><dd>${model.limits.context_window ? model.limits.context_window.toLocaleString("zh-CN") + " tokens" : "未公开"}</dd></div><div><dt>最大输出</dt><dd>${model.limits.max_output_tokens ? model.limits.max_output_tokens.toLocaleString("zh-CN") + " tokens" : "未公开"}</dd></div><div><dt>总参数量</dt><dd>${formatParameterCount(model.parameters?.total)}</dd></div><div><dt>激活参数量</dt><dd>${formatParameterCount(model.parameters?.active)}</dd></div><div><dt>输入模态</dt><dd>${formatModalities(model.input_modalities)}</dd></div><div><dt>输出模态</dt><dd>${formatModalities(model.output_modalities)}</dd></div><div><dt>权重访问</dt><dd>${escapeHtml(weightLabels[model.distribution.weight_access] || model.distribution.weight_access)}</dd></div></dl></section><section class="detail-section"><h3>来源与字段证据</h3><div class="source-list">${sources || "<p>暂无公开证据。</p>"}</div></section><section class="detail-section"><h3>变更记录</h3>${changes}</section>`;
  }

  function offeringsMarkup(offerings) {
    return offerings
      .map((offering) => {
        const features = assessmentMarkup(offering.features || [], featureLabels);
        const pricing = pricingMarkup(offering.pricing || []);
        return `<article class="offering-item"><div class="offering-heading"><strong>${escapeHtml(offering.channel_name || offering.channel)}</strong><span class="status status-${escapeHtml(offering.status)}">${escapeHtml(statusLabels[offering.status] || offering.status)}</span></div><code>${escapeHtml(offering.api_model_id)}</code><div class="capability-list">${features || "<span>暂无已核验特性</span>"}</div>${pricing}</article>`;
      })
      .join("");
  }

  function pricingMarkup(schedules) {
    const schedule = schedules.find((item) => !item.effective_to) || schedules[0];
    if (!schedule) return "";
    const tiers = schedule.tiers.map((tier) => {
      const rates = [["输入", tier.input_rate], ["缓存输入", tier.cached_input_rate], ["缓存写入", tier.cache_write_rate], ["缓存写入 5m", tier.cache_write_5m_rate], ["缓存写入 1h", tier.cache_write_1h_rate], ["输出", tier.output_rate]]
        .filter(([, value]) => value !== null && value !== undefined)
        .map(([label, value]) => `${label} ${schedule.currency} ${Number(value).toLocaleString("zh-CN", { maximumFractionDigits: 8 })}`)
        .join(" · ");
      return rates ? `<li><strong>${escapeHtml(tier.name)}</strong><span>${escapeHtml(rates)}</span></li>` : "";
    }).join("");
    return tiers ? `<div class="pricing-summary"><span>每 ${schedule.unit_tokens.toLocaleString("zh-CN")} tokens</span><ul>${tiers}</ul><a href="${safeUrl(schedule.source_url)}" target="_blank" rel="noopener noreferrer">价格来源 ↗</a></div>` : "";
  }

  function formatParameterCount(value) {
    return value ? `${compactNumber(value)} (${value.toLocaleString("zh-CN")})` : "未公开";
  }

  function summaryTags(model) {
    const capabilities = model.capabilities.filter((item) => item.status !== "unsupported").map((item) => capabilityLabels[item.id] || item.id);
    const features = model.offerings.flatMap((offering) => offering.features || []).filter((item) => item.status !== "unsupported").map((item) => featureLabels[item.id] || item.id);
    return [...new Set([...capabilities, ...features])];
  }

  function assessmentMarkup(items, labels) {
    return items.map((item) => `<a class="tag" href="${safeUrl(item.evidence_url)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(item.status)} · ${escapeHtml(item.basis)}">${escapeHtml(labels[item.id] || item.id)}</a>`).join("");
  }

  function formatModalities(values) {
    return values?.length ? escapeHtml(values.map((item) => modalityLabels[item] || item).join(" / ")) : "未公开";
  }

  function uniqueSources(evidence) {
    const sources = new Map();
    evidence.forEach((item) => { const key = item.source_url; const current = sources.get(key) || { source_name: item.source_name, source_url: item.source_url, verified_at: item.verified_at, confidence: item.confidence, fields: [] }; current.fields.push(item.field_name); sources.set(key, current); });
    return [...sources.values()];
  }

  function clearFilters() {
    elements.search.value = ""; elements.provider.value = ""; state.provider = ""; elements.after.value = ""; elements.before.value = "";
    document.querySelectorAll('#filter-panel input[type="checkbox"]').forEach((input) => { input.checked = false; });
    loadModels();
  }

  function isMobileFilters() { return window.innerWidth < 768; }

  function syncFilterChrome() {
    if (isMobileFilters()) {
      elements.filters.hidden = false;
      return;
    }
    document.body.classList.remove("filter-open");
    elements.filterTrigger.setAttribute("aria-expanded", "false");
    elements.scrim.hidden = true;
    elements.filters.hidden = false;
  }

  function toggleFilters() {
    if (!isMobileFilters()) return;
    const opening = !document.body.classList.contains("filter-open");
    document.body.classList.toggle("filter-open", opening);
    elements.filterTrigger.setAttribute("aria-expanded", String(opening));
    elements.scrim.hidden = !opening;
  }

  function closeFilters() {
    document.body.classList.remove("filter-open");
    elements.filterTrigger.setAttribute("aria-expanded", "false");
    elements.scrim.hidden = true;
  }

  function hydrateFromUrl() {
    const params = new URLSearchParams(location.search);
    elements.search.value = params.get("q") || ""; state.provider = params.get("provider") || ""; elements.sort.value = params.get("sort") || "-release_date"; elements.after.value = params.get("released_after") || ""; elements.before.value = params.get("released_before") || "";
    ["status", "capability", "offering_feature", "input_modality", "weight_access"].forEach((name) => (params.get(name) || "").split(",").filter(Boolean).forEach((value) => { const input = document.querySelector(`input[name="${name}"][value="${CSS.escape(value)}"]`); if (input) input.checked = true; }));
  }
  function syncUrl() { const params = buildQuery(); params.delete("limit"); if (elements.sort.value === "-release_date") params.delete("sort"); history.replaceState(null, "", `${location.pathname}${params.size ? `?${params}` : ""}${location.hash}`); }

  function setupTheme() {
    const saved = localStorage.getItem("llm-hub-theme"); if (saved) document.documentElement.dataset.theme = saved;
    $("#theme-toggle").addEventListener("click", () => { const dark = document.documentElement.dataset.theme === "dark" || (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches); const next = dark ? "light" : "dark"; document.documentElement.dataset.theme = next; localStorage.setItem("llm-hub-theme", next); });
  }

  async function readError(response) { try { const payload = await response.json(); return payload.error?.message || `请求失败 (${response.status})`; } catch (_) { return `请求失败 (${response.status})`; } }
  function formatDate(value) { if (!value) return "未公开"; const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value); return Number.isNaN(date.getTime()) ? "未公开" : new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "UTC" }).format(date); }
  function compactNumber(value) { return new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 }).format(value); }
  function initials(name) { return name.split(/\s+/).map((part) => part[0]).join("").slice(0, 2).toUpperCase(); }
  function loadProviderLogo(container, provider) {
    const image = container.querySelector(".provider-inline-logo img");
    if (!image || !isSafeLogoUrl(provider.logo_url)) return;
    image.addEventListener("load", () => {
      image.parentElement.classList.add("has-image");
    });
    image.addEventListener("error", () => {
      image.parentElement.classList.remove("has-image");
      image.removeAttribute("src");
    });
    image.hidden = false;
    image.src = provider.logo_url;
  }
  function isSafeLogoUrl(value) {
    const url = String(value || "");
    return url.startsWith("/static/provider-logos/") || /^https:\/\//i.test(url);
  }
  function localizeCountry(value) { return { "United States": "美国", China: "中国", France: "法国", Canada: "加拿大", Israel: "以色列" }[value] || value || "全球"; }
  function changeLabel(type) { return { model_discovered: "首次收录", metadata_changed: "元数据更新", lifecycle_changed: "生命周期变化" }[type] || type; }
  function escapeHtml(value) { return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]); }
  function safeUrl(value) { const url = String(value || ""); return /^https:\/\//i.test(url) ? escapeHtml(url) : "#"; }

  let searchTimer;
  elements.search.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => loadModels(), 240); });
  elements.sort.addEventListener("change", () => loadModels());
  elements.provider.addEventListener("change", () => { state.provider = elements.provider.value; loadModels(); });
  elements.after.addEventListener("change", () => loadModels()); elements.before.addEventListener("change", () => loadModels());
  document.querySelectorAll('#filter-panel input[type="checkbox"]').forEach((input) => input.addEventListener("change", () => loadModels()));
  $("#clear-filters").addEventListener("click", clearFilters); document.querySelectorAll("[data-clear-filters]").forEach((button) => button.addEventListener("click", clearFilters));
  elements.loadMore.addEventListener("click", () => loadModels({ append: true })); $("#retry-button").addEventListener("click", () => loadModels());
  elements.filterTrigger.addEventListener("click", toggleFilters); $("#filter-done").addEventListener("click", closeFilters); elements.scrim.addEventListener("click", closeFilters);
  $("#dialog-close").addEventListener("click", () => elements.dialog.close()); elements.dialog.addEventListener("click", (event) => { if (event.target === elements.dialog) elements.dialog.close(); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("filter-open")) closeFilters();
  });
  window.addEventListener("resize", syncFilterChrome);

  hydrateFromUrl(); setupTheme(); syncFilterChrome(); Promise.allSettled([loadProviders(), loadHealth()]).then(renderActiveFilters); loadModels();
})();
