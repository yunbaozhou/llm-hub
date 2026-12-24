(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const slug = document.body.dataset.providerSlug;
  let providerData = null;
  let activeFamily = "";
  let modelQuery = "";

  const capabilityLabels = {
    reasoning: "推理",
    multilingual: "多语言",
  };
  const featureLabels = { tool_calling: "工具调用", structured_output: "结构化输出", streaming: "流式输出", batch: "批处理", prompt_caching: "提示缓存", fine_tuning: "微调" };
  const modalityLabels = { text: "文本", image: "图像", audio: "音频", video: "视频", file: "文件" };
  const weightLabels = { open: "开放", restricted: "受限", closed: "关闭", unknown: "未知" };
  const statusLabels = {
    announced: "已公布",
    preview: "预览",
    active: "正常可用",
    legacy: "旧版",
    deprecated: "已废弃",
    retired: "已下线",
    unknown: "待确认",
  };

  const elements = {
    dialog: $("#model-dialog"),
    detailContent: $("#detail-content"),
    detailTitle: $("#detail-title"),
    detailProvider: $("#detail-provider"),
  };

  function setupTheme() {
    const saved = localStorage.getItem("llm-hub-theme");
    if (saved) document.documentElement.dataset.theme = saved;
    $("#theme-toggle").addEventListener("click", () => {
      const dark =
        document.documentElement.dataset.theme === "dark" ||
        (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
      const next = dark ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("llm-hub-theme", next);
    });
  }

  async function loadProvider() {
    try {
      const response = await fetch(`/v1/providers/${encodeURIComponent(slug)}`, { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(await readError(response));
      providerData = await response.json();
      render(providerData);
    } catch (error) {
      $("#provider-loading").hidden = true;
      $("#provider-error-message").textContent = error.message || "请稍后重试。";
      $("#provider-error").hidden = false;
    }
  }

  function render(provider) {
    const brand = safeBrandColor(provider.brand_color);
    document.title = `${provider.name} · LLM Hub`;
    $("#breadcrumb-name").textContent = provider.name;
    $("#vendor-hero").style.setProperty("--vendor-brand", brand);
    renderProviderLogo(provider);
    $("#provider-slug").textContent = provider.slug;
    $("#provider-name").textContent = provider.name;
    $("#provider-location").textContent = localizeCountry(provider.headquarters);
    $("#provider-description").textContent =
      provider.description || `${provider.name} 官方模型目录与版本元数据。`;
    $("#provider-website").href = safeUrl(provider.website_url);
    $("#catalog-deep-link").href = `/?provider=${encodeURIComponent(provider.slug)}`;
    $("#metric-models").textContent = provider.model_count;
    $("#metric-families").textContent = provider.families.length;
    $("#metric-channels").textContent = provider.channels.length;
    $("#metric-verified").textContent = formatDate(provider.last_verified_at);
    const showChannels = provider.channels.length > 1;
    $("#vendor-channels-link").hidden = !showChannels;
    $("#vendor-channels").hidden = !showChannels;
    $("#provider-channels").replaceChildren(
      ...provider.channels.map((channel) => channelCard(channel, provider.website_url)),
    );
    $("#provider-sources").replaceChildren(...provider.sources.map(sourceCard));
    $("#vendor-sources-empty").hidden = provider.sources.length !== 0;
    renderFamilyFilter(provider.families);
    renderModels();
    $("#provider-loading").hidden = true;
    $("#provider-view").hidden = false;
    setupSubnav();
  }

  function renderFamilyFilter(families) {
    const bar = $("#family-filter");
    bar.replaceChildren();
    bar.hidden = families.length <= 1;
    if (bar.hidden) return;
    const all = document.createElement("button");
    all.type = "button";
    all.className = "family-chip is-active";
    all.textContent = "全部";
    all.addEventListener("click", () => selectFamily(""));
    bar.appendChild(all);
    families.forEach((family) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "family-chip";
      chip.textContent = family.name;
      chip.addEventListener("click", () => selectFamily(family.slug));
      bar.appendChild(chip);
    });
  }

  function selectFamily(familySlug) {
    activeFamily = familySlug;
    document.querySelectorAll(".family-chip").forEach((chip) => {
      const isAll = chip.textContent === "全部" && !familySlug;
      const isMatch = providerData?.families.some((f) => f.slug === familySlug && f.name === chip.textContent);
      chip.classList.toggle("is-active", isAll || isMatch);
    });
    renderModels();
  }

  function renderModels() {
    if (!providerData) return;
    const query = modelQuery.trim().toLowerCase();
    const models = providerData.models.filter((model) => {
      if (activeFamily && model.family.slug !== activeFamily) return false;
      if (!query) return true;
      const offeringIds = model.offerings.map((offering) => offering.api_model_id).join(" ");
      const haystack = [model.display_name, model.family.name, offeringIds].join(" ").toLowerCase();
      return haystack.includes(query);
    });
    $("#provider-models").replaceChildren(...models.map(modelRow));
    $("#vendor-models-empty").hidden = models.length !== 0;
  }

  function modelRow(model) {
    const row = document.createElement("div");
    row.className = "registry-row";
    row.setAttribute("role", "row");
    const offerings = model.offerings.length
      ? model.offerings.map(registryOfferingMarkup).join("")
      : '<span class="registry-offering-empty">未公开</span>';
    row.innerHTML = `
      <div class="registry-cell registry-cell-main" role="cell">
        <span class="registry-family">${escapeHtml(model.family.name)}</span>
        <strong class="registry-model-name">${escapeHtml(model.display_name)}</strong>
        <span class="registry-capabilities">${summaryTags(model)
          .slice(0, 3)
          .map((item) => `<span class="tag tag-subtle">${escapeHtml(item)}</span>`)
          .join("")}</span>
      </div>
      <div class="registry-cell registry-cell-mono" role="cell">
        <div class="registry-offerings">${offerings}</div>
      </div>
      <div class="registry-cell registry-cell-mono" role="cell">${model.limits.context_window ? compactNumber(model.limits.context_window) : "未公开"}</div>
      <div class="registry-cell registry-cell-mono" role="cell">${formatDate(model.release_date)}</div>
      <div class="registry-cell" role="cell"><span class="status status-${escapeHtml(model.lifecycle.status)}">${escapeHtml(statusLabels[model.lifecycle.status] || model.lifecycle.status)}</span></div>
      <div class="registry-cell registry-cell-action" role="cell">
        <button type="button" class="row-detail-button" aria-label="查看 ${escapeHtml(model.display_name)} 详情">详情</button>
      </div>`;
    row.querySelector(".row-detail-button").addEventListener("click", () => showDetail(model.id));
    row.querySelectorAll(".copy-chip").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        copyText(event.currentTarget.dataset.copy, event.currentTarget);
      });
    });
    return row;
  }

  function registryOfferingMarkup(offering) {
    return `<div class="registry-offering">
      <span class="registry-channel">${escapeHtml(offering.channel_name || offering.channel)}</span>
      <span class="registry-offering-id">
        <code class="api-id">${escapeHtml(offering.api_model_id)}</code>
        <button type="button" class="copy-chip" data-copy="${escapeHtml(offering.api_model_id)}" aria-label="复制 ${escapeHtml(offering.channel_name || offering.channel)} API ID">复制</button>
      </span>
    </div>`;
  }

  function channelCard(channel, websiteUrl) {
    const card = document.createElement("article");
    card.className = "channel-card";
    const showBaseUrl = channel.base_url && channel.base_url !== websiteUrl;
    card.innerHTML = `
      <div class="channel-card-top">
        <strong>${escapeHtml(channel.name)}</strong>
        <span class="tag tag-subtle">${channel.channel_type === "native" ? "原生 API" : escapeHtml(channel.channel_type)}</span>
      </div>
      ${showBaseUrl ? `<code class="channel-url">${escapeHtml(channel.base_url)}</code>` : ""}`;
    return card;
  }

  function sourceCard(source) {
    const card = document.createElement("a");
    card.className = "source-card";
    card.href = safeUrl(source.url);
    card.target = "_blank";
    card.rel = "noopener noreferrer";
    card.innerHTML = `
      <div>
        <strong>${escapeHtml(source.name)}</strong>
        <span class="source-card-type">${escapeHtml(source.source_type)}</span>
      </div>
      <span class="source-card-meta">${source.last_success_at ? `最近成功 ${formatDate(source.last_success_at)}` : "尚未成功采集"}</span>
      <span class="source-card-arrow" aria-hidden="true">↗</span>`;
    return card;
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
      elements.detailProvider.innerHTML = `<span class="provider-detail-label"><span class="provider-inline-logo" aria-hidden="true"><span>${escapeHtml(initials(model.provider.name))}</span><img alt="" decoding="async" referrerpolicy="no-referrer" hidden></span>${escapeHtml(model.provider.name)}</span> / ${escapeHtml(model.family.name)}`;
      loadInlineProviderLogo(elements.detailProvider, model.provider);
      elements.detailTitle.textContent = model.display_name;
      elements.detailContent.innerHTML = detailMarkup(model);
    } catch (error) {
      elements.detailContent.innerHTML = `<div class="state-panel state-error"><h3>详情读取失败</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
  }

  function detailMarkup(model) {
    const capabilities = assessmentMarkup(model.capabilities, capabilityLabels);
    const offerings = offeringsMarkup(model.offerings);
    const sources = uniqueSources(model.evidence)
      .map(
        (item) =>
          `<div class="source-item"><a href="${safeUrl(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.source_name)} ↗</a><div class="source-meta"><span>${escapeHtml(item.fields.join("、"))}</span><span>核验于 ${formatDate(item.verified_at)}</span><span>${escapeHtml(item.confidence)} confidence</span></div></div>`,
      )
      .join("");
    const changes = model.changes.length
      ? `<ol class="change-list">${model.changes
          .slice(0, 8)
          .map((change) => `<li><time>${formatDate(change.discovered_at)}</time>${escapeHtml(changeLabel(change.event_type))}</li>`)
          .join("")}</ol>`
      : '<p class="detail-description">暂无后续变更事件。</p>';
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
    evidence.forEach((item) => {
      const key = item.source_url;
      const current = sources.get(key) || {
        source_name: item.source_name,
        source_url: item.source_url,
        verified_at: item.verified_at,
        confidence: item.confidence,
        fields: [],
      };
      current.fields.push(item.field_name);
      sources.set(key, current);
    });
    return [...sources.values()];
  }

  function setupSubnav() {
    const nav = $(".vendor-subnav");
    const indicator = $(".vendor-subnav-indicator");
    const links = [...document.querySelectorAll(".vendor-subnav-link")].filter((link) => !link.hidden);
    const sections = links.map((link) => document.querySelector(link.getAttribute("href"))).filter(Boolean);
    let navigationTimer;

    function setActiveLink(link) {
      if (!link) return;
      links.forEach((item) => {
        const isActive = item === link;
        item.classList.toggle("is-active", isActive);
        if (isActive) item.setAttribute("aria-current", "location");
        else item.removeAttribute("aria-current");
      });
      indicator.style.width = `${link.offsetWidth}px`;
      indicator.style.height = `${link.offsetHeight}px`;
      indicator.style.transform = `translate3d(${link.offsetLeft}px, ${link.offsetTop}px, 0)`;
    }

    function stickyOffset() {
      const headerHeight = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-height")) || 0;
      return headerHeight + 8 + nav.offsetHeight + 16;
    }

    function syncActiveSection() {
      if (navigationTimer) return;
      const activationLine = stickyOffset() + 8;
      const atPageEnd = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
      let activeSection = sections[0];
      sections.forEach((section) => {
        if (section.getBoundingClientRect().top <= activationLine) activeSection = section;
      });
      if (atPageEnd) activeSection = sections.at(-1);
      setActiveLink(links.find((link) => link.getAttribute("href") === `#${activeSection.id}`));
    }

    links.forEach((link) => {
      link.addEventListener("click", (event) => {
        const target = document.querySelector(link.getAttribute("href"));
        if (!target) return;
        event.preventDefault();
        clearTimeout(navigationTimer);
        setActiveLink(link);
        history.replaceState(null, "", link.getAttribute("href"));
        window.scrollTo({
          top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - stickyOffset()),
          behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
        });
        navigationTimer = setTimeout(() => {
          navigationTimer = null;
          syncActiveSection();
        }, 700);
      });
    });

    const observer = new IntersectionObserver(
      syncActiveSection,
      { rootMargin: "0px 0px -65% 0px", threshold: [0, 1] },
    );
    sections.forEach((section) => observer.observe(section));
    new ResizeObserver(() => setActiveLink($(".vendor-subnav-link.is-active"))).observe(nav);
    requestAnimationFrame(syncActiveSection);
  }

  async function copyText(value, button) {
    if (!value || value === "未公开") return;
    try {
      await navigator.clipboard.writeText(value);
      const original = button.textContent;
      button.textContent = "已复制";
      setTimeout(() => {
        button.textContent = original;
      }, 1400);
    } catch (_) {
      /* Clipboard may be unavailable. */
    }
  }

  let modelSearchTimer;
  $("#vendor-model-search").addEventListener("input", (event) => {
    modelQuery = event.target.value;
    clearTimeout(modelSearchTimer);
    modelSearchTimer = setTimeout(renderModels, 180);
  });

  $("#dialog-close").addEventListener("click", () => elements.dialog.close());
  elements.dialog.addEventListener("click", (event) => {
    if (event.target === elements.dialog) elements.dialog.close();
  });

  async function readError(response) {
    try {
      const payload = await response.json();
      return response.status === 404 ? "未找到这个厂商。" : payload.error?.message || `请求失败 (${response.status})`;
    } catch (_) {
      return `请求失败 (${response.status})`;
    }
  }

  function formatDate(value) {
    if (!value) return "未公开";
    const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
    return Number.isNaN(date.getTime())
      ? "未公开"
      : new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "UTC" }).format(date);
  }

  function compactNumber(value) {
    return new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 }).format(value);
  }

  function initials(name) {
    return name
      .split(/\s+/)
      .map((part) => part[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();
  }

  function renderProviderLogo(provider) {
    const emblem = $("#provider-emblem");
    emblem.innerHTML = `<span class="vendor-emblem-initials">${escapeHtml(initials(provider.name))}</span><img class="vendor-emblem-image" alt="" decoding="async" referrerpolicy="no-referrer" hidden>`;
    const image = emblem.querySelector(".vendor-emblem-image");
    if (!isSafeLogoUrl(provider.logo_url)) return;
    image.addEventListener("load", () => {
      emblem.classList.add("has-image");
    });
    image.addEventListener("error", () => {
      emblem.classList.remove("has-image");
      image.removeAttribute("src");
    });
    image.hidden = false;
    image.src = provider.logo_url;
  }

  function loadInlineProviderLogo(container, provider) {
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

  function localizeCountry(value) {
    return (
      { "United States": "美国", China: "中国", France: "法国", Canada: "加拿大", Israel: "以色列" }[value] ||
      value ||
      "全球"
    );
  }

  function safeBrandColor(value) {
    return /^#[0-9A-Fa-f]{6}$/.test(String(value || "")) ? value : "#6366f1";
  }

  function safeUrl(value) {
    const url = String(value || "");
    return /^https:\/\//i.test(url) ? escapeHtml(url) : "#";
  }

  function changeLabel(type) {
    return { model_discovered: "首次收录", metadata_changed: "元数据更新", lifecycle_changed: "生命周期变化" }[type] || type;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
  }

  setupTheme();
  loadProvider();
})();
