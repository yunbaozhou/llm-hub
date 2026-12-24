(() => {
  "use strict";

  const lifecycleValues = ["announced", "preview", "active", "legacy", "deprecated", "retired", "unknown"];
  const modelTypes = ["generative", "embedding", "reranker", "moderation", "image_generation", "audio_generation", "unknown"];
  const weightValues = ["open", "restricted", "closed", "unknown"];
  const idTypes = ["fixed", "alias", "channel"];
  const PAGE_SIZE = 20;
  const statusLabels = {
    announced: "已公布", preview: "预览", active: "可用", legacy: "旧版",
    deprecated: "已废弃", retired: "已下线", unknown: "未知"
  };

  const state = {
    key: sessionStorage.getItem("llm-hub-admin-key") || "",
    models: [],
    providers: [],
    options: { providers: [], families: [], channels: [], sources: [] },
    view: "models",
    editing: null,
    providerEditing: null,
    action: null,
    timer: null,
    loadSequence: 0,
    providerLoadSequence: 0,
    modelPage: { number: 1, total: 0, total_pages: 1, has_previous: false, has_next: false, activeCount: 0, inactiveCount: 0 },
    providerPage: { number: 1, total: 0, total_pages: 1, has_previous: false, has_next: false, activeCount: 0, inactiveCount: 0 }
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const elements = {
    authDialog: $("#auth-dialog"), authForm: $("#auth-form"), adminKey: $("#admin-key"), authError: $("#auth-error"),
    lock: $("#lock-button"), sessionLabel: $("#session-label"), create: $("#create-button"), pageTitle: $("#page-title"), pageDescription: $("#page-description"), tabs: document.querySelectorAll("[data-view]"), workspaces: document.querySelectorAll("[data-workspace]"),
    search: $("#search-input"), provider: $("#provider-filter"), publication: $("#publication-filter"), sort: $("#sort-select"),
    rows: $("#model-rows"), loading: $("#loading-state"), empty: $("#empty-state"), error: $("#error-state"), errorMessage: $("#error-message"), retry: $("#retry-button"),
    modelPagination: $("#model-pagination"), modelPageSummary: $("#model-page-summary"), modelPagePosition: $("#model-page-position"), modelPagePrevious: $("#model-page-previous"), modelPageNext: $("#model-page-next"),
    resultCount: $("#result-count"), activeCount: $("#active-count"), inactiveCount: $("#inactive-count"), filterSummary: $("#filter-summary"), resetFilters: $("#reset-filters"),
    editor: $("#editor-dialog"), form: $("#model-form"), editorTitle: $("#editor-title"), editorClose: $("#editor-close"), cancel: $("#cancel-button"), save: $("#save-button"), formError: $("#form-error"),
    providerSearch: $("#provider-search-input"), providerPublication: $("#provider-publication-filter"), providerSort: $("#provider-sort-select"), providerRows: $("#provider-rows"), providerLoading: $("#provider-loading-state"), providerEmpty: $("#provider-empty-state"), providerError: $("#provider-error-state"), providerErrorMessage: $("#provider-error-message"), providerRetry: $("#provider-retry-button"), providerFilterSummary: $("#provider-filter-summary"), providerResetFilters: $("#provider-reset-filters"),
    providerPagination: $("#provider-pagination"), providerPageSummary: $("#provider-page-summary"), providerPagePosition: $("#provider-page-position"), providerPagePrevious: $("#provider-page-previous"), providerPageNext: $("#provider-page-next"),
    providerEditor: $("#provider-editor-dialog"), providerForm: $("#provider-form"), providerEditorTitle: $("#provider-editor-title"), providerEditorClose: $("#provider-editor-close"), providerCancel: $("#provider-cancel-button"), providerSave: $("#provider-save-button"), providerFormError: $("#provider-form-error"),
    actionDialog: $("#action-dialog"), actionForm: $("#action-form"), actionTitle: $("#action-title"), actionDescription: $("#action-description"), actionReason: $("#action-reason"), actionError: $("#action-error"), actionCancel: $("#action-cancel"), actionConfirm: $("#action-confirm"),
    toast: $("#toast")
  };

  function setAuthenticated(authenticated) {
    document.body.classList.toggle("is-authenticated", authenticated);
    elements.sessionLabel.textContent = authenticated ? "管理员会话" : "未验证";
    elements.lock.hidden = !authenticated;
  }

  async function api(path, options = {}) {
    const response = await fetch(`/admin/api${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Admin-Key": state.key,
        ...(options.headers || {})
      }
    });
    if (response.status === 401 || response.status === 503) {
      lock();
      throw new Error(response.status === 503 ? "后台管理员密钥尚未配置。" : "管理员密钥无效。" );
    }
    if (!response.ok) {
      let message = `请求失败 (${response.status})`;
      try {
        const payload = await response.json();
        message = payload.error?.message || payload.detail || message;
      } catch (_) { /* Keep the status-based message. */ }
      throw new Error(message);
    }
    return response.status === 204 ? null : response.json();
  }

  function lock() {
    state.key = "";
    state.models = [];
    state.providers = [];
    state.loadSequence += 1;
    state.providerLoadSequence += 1;
    sessionStorage.removeItem("llm-hub-admin-key");
    setAuthenticated(false);
    elements.rows.replaceChildren();
    if (!elements.authDialog.open) elements.authDialog.showModal();
  }

  async function authenticate(key) {
    state.key = key;
    try {
      state.options = await api("/options");
      sessionStorage.setItem("llm-hub-admin-key", key);
      setAuthenticated(true);
      elements.authError.hidden = true;
      elements.authDialog.close();
      setupStaticOptions();
      await loadModels();
    } catch (error) {
      elements.authError.textContent = error.message;
      elements.authError.hidden = false;
      if (!elements.authDialog.open) elements.authDialog.showModal();
    }
  }

  function setView(view) {
    state.view = view;
    elements.tabs.forEach((tab) => {
      const active = tab.dataset.view === view;
      tab.classList.toggle("is-active", active);
      if (active) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
    });
    elements.workspaces.forEach((workspace) => { workspace.hidden = workspace.dataset.workspace !== view; });
    const providers = view === "providers";
    elements.pageTitle.textContent = providers ? "厂商管理" : "模型版本";
    elements.pageDescription.textContent = providers
      ? "维护厂商身份、官网信息与目录发布状态。"
      : "维护模型元数据、发布状态与 API 调用标识。";
    elements.create.innerHTML = `<span aria-hidden="true">+</span> ${providers ? "新增厂商" : "新增模型"}`;
    if (providers) {
      renderProviderStats();
      loadProviders();
    } else {
      renderModelStats();
    }
  }

  async function loadModels() {
    const loadSequence = ++state.loadSequence;
    const providerId = elements.provider.value;
    elements.loading.hidden = false;
    elements.empty.hidden = true;
    elements.error.hidden = true;
    elements.rows.replaceChildren();
    const params = new URLSearchParams({
      publication: elements.publication.value,
      sort: elements.sort.value,
      page: String(state.modelPage.number),
      limit: String(PAGE_SIZE)
    });
    if (elements.search.value.trim()) params.set("q", elements.search.value.trim());
    if (providerId) params.set("provider_id", providerId);
    try {
      const payload = await api(`/models?${params}`);
      if (loadSequence !== state.loadSequence) return;
      state.models = providerId
        ? payload.data.filter((item) => item.provider_id === providerId)
        : payload.data;
      state.modelPage = {
        ...payload.page,
        activeCount: payload.active_count,
        inactiveCount: payload.inactive_count
      };
      renderModels();
    } catch (error) {
      if (loadSequence !== state.loadSequence) return;
      elements.errorMessage.textContent = error.message;
      elements.error.hidden = false;
    } finally {
      if (loadSequence === state.loadSequence) elements.loading.hidden = true;
    }
  }

  function renderModels() {
    elements.rows.replaceChildren(...state.models.map(modelRow));
    renderModelStats();
    renderPagination("models");
    elements.empty.hidden = state.models.length !== 0;
    updateFilterSummary();
  }

  function renderModelStats() {
    elements.resultCount.textContent = String(state.modelPage.total);
    elements.activeCount.textContent = String(state.modelPage.activeCount);
    elements.inactiveCount.textContent = String(state.modelPage.inactiveCount);
  }

  async function loadProviders() {
    const loadSequence = ++state.providerLoadSequence;
    elements.providerLoading.hidden = false;
    elements.providerEmpty.hidden = true;
    elements.providerError.hidden = true;
    elements.providerRows.replaceChildren();
    const params = new URLSearchParams({
      publication: elements.providerPublication.value,
      sort: elements.providerSort.value,
      page: String(state.providerPage.number),
      limit: String(PAGE_SIZE)
    });
    if (elements.providerSearch.value.trim()) params.set("q", elements.providerSearch.value.trim());
    try {
      const payload = await api(`/providers?${params}`);
      if (loadSequence !== state.providerLoadSequence) return;
      state.providers = payload.data;
      state.providerPage = {
        ...payload.page,
        activeCount: payload.active_count,
        inactiveCount: payload.inactive_count
      };
      renderProviders();
    } catch (error) {
      if (loadSequence !== state.providerLoadSequence) return;
      elements.providerErrorMessage.textContent = error.message;
      elements.providerError.hidden = false;
    } finally {
      if (loadSequence === state.providerLoadSequence) elements.providerLoading.hidden = true;
    }
  }

  function renderProviders() {
    elements.providerRows.replaceChildren(...state.providers.map(providerRow));
    renderProviderStats();
    renderPagination("providers");
    elements.providerEmpty.hidden = state.providers.length !== 0;
    updateProviderFilterSummary();
  }

  function renderProviderStats() {
    elements.resultCount.textContent = String(state.providerPage.total);
    elements.activeCount.textContent = String(state.providerPage.activeCount);
    elements.inactiveCount.textContent = String(state.providerPage.inactiveCount);
  }

  function renderPagination(resource) {
    const isProvider = resource === "providers";
    const page = isProvider ? state.providerPage : state.modelPage;
    const pagination = isProvider ? elements.providerPagination : elements.modelPagination;
    const summary = isProvider ? elements.providerPageSummary : elements.modelPageSummary;
    const position = isProvider ? elements.providerPagePosition : elements.modelPagePosition;
    const previous = isProvider ? elements.providerPagePrevious : elements.modelPagePrevious;
    const next = isProvider ? elements.providerPageNext : elements.modelPageNext;
    pagination.hidden = page.total === 0;
    summary.textContent = `共 ${page.total} 条记录，每页 ${PAGE_SIZE} 条`;
    position.textContent = `${page.number} / ${page.total_pages}`;
    previous.disabled = !page.has_previous;
    next.disabled = !page.has_next;
  }

  function providerLogo(name, color, logoUrl) {
    const initial = Array.from(String(name || "?").trim())[0]?.toUpperCase() || "?";
    const safeColor = /^#[0-9a-fA-F]{6}$/.test(color || "") ? color : "#6e6e73";
    const safeLogoUrl = String(logoUrl || "");
    const image = safeLogoUrl.startsWith("/static/provider-logos/") || /^https:\/\//i.test(safeLogoUrl)
      ? `<img src="${escapeHtml(safeLogoUrl)}" alt="" loading="lazy" decoding="async">`
      : "";
    return `<span class="provider-logo" role="img" aria-label="${escapeHtml(name)} Logo"><input class="provider-logo-color" type="color" value="${safeColor}" tabindex="-1" aria-hidden="true" disabled><span class="provider-logo-letter" aria-hidden="true">${escapeHtml(initial)}</span>${image}</span>`;
  }

  function bindLogoFallback(row) {
    row.querySelectorAll(".provider-logo img").forEach((image) => {
      image.addEventListener("error", () => { image.hidden = true; }, { once: true });
    });
  }

  function providerRow(provider) {
    const row = document.createElement("tr");
    row.classList.toggle("is-inactive", !provider.is_active);
    row.innerHTML = `
      <td data-label="厂商"><span class="provider-identity">${providerLogo(provider.name, provider.brand_color, provider.logo_url)}<span><span class="model-primary">${escapeHtml(provider.name)}</span><code class="model-secondary">${escapeHtml(provider.slug)}</code></span></span></td>
      <td data-label="总部 / 官网"><span class="model-primary">${escapeHtml(provider.headquarters || "未设置")}</span><a class="model-secondary provider-link" href="${escapeHtml(provider.website_url)}" target="_blank" rel="noreferrer">${escapeHtml(provider.website_url)}</a></td>
      <td data-label="模型数据"><span class="count-pair"><strong>${provider.model_count}</strong> 个版本</span><span class="model-secondary">${provider.family_count} 个家族</span></td>
      <td data-label="接入配置"><span class="count-pair"><strong>${provider.channel_count}</strong> 个渠道</span><span class="model-secondary">${provider.source_count} 个来源</span></td>
      <td data-label="状态"><span class="status-badge ${provider.is_active ? "is-active" : "is-inactive"}">${provider.is_active ? "有效" : "无效"}</span></td>
      <td data-label="操作"><div class="row-actions">
        <button class="row-menu-button" type="button" data-action="edit">编辑</button>
        <button class="row-menu-button" type="button" data-action="toggle">${provider.is_active ? "设为无效" : "恢复"}</button>
        <button class="row-menu-button is-danger" type="button" data-action="delete">删除</button>
      </div></td>`;
    bindLogoFallback(row);
    row.querySelector('[data-action="edit"]').addEventListener("click", () => openProviderEditor(provider));
    row.querySelector('[data-action="toggle"]').addEventListener("click", () => openAction(provider, provider.is_active ? "invalidate" : "restore", "providers"));
    row.querySelector('[data-action="delete"]').addEventListener("click", () => openAction(provider, "delete", "providers"));
    return row;
  }

  function modelRow(model) {
    const row = document.createElement("tr");
    row.classList.toggle("is-inactive", !model.is_active);
    row.innerHTML = `
      <td data-label="模型"><span class="model-primary">${escapeHtml(model.display_name)}</span><span class="model-secondary">${escapeHtml(model.version_name)}</span></td>
      <td data-label="厂商 / 家族"><span class="provider-identity">${providerLogo(model.provider_name, model.provider_brand_color, model.provider_logo_url)}<span><span class="model-primary">${escapeHtml(model.provider_name)}</span><span class="model-secondary">${escapeHtml(model.family_name)}</span></span></span></td>
      <td data-label="API 模型 ID"><code class="api-id">${escapeHtml(model.offering?.api_model_id || "未设置")}</code></td>
      <td data-label="生命周期"><span class="status-badge">${escapeHtml(statusLabels[model.lifecycle_status] || model.lifecycle_status)}</span></td>
      <td data-label="发布"><span class="status-badge ${model.is_active ? "is-active" : "is-inactive"}">${model.is_active ? "有效" : "无效"}</span></td>
      <td data-label="操作"><div class="row-actions">
        <button class="row-menu-button" type="button" data-action="edit">编辑</button>
        <button class="row-menu-button" type="button" data-action="toggle">${model.is_active ? "设为无效" : "恢复"}</button>
        <button class="row-menu-button is-danger" type="button" data-action="delete">删除</button>
      </div></td>`;
    bindLogoFallback(row);
    row.querySelector('[data-action="edit"]').addEventListener("click", () => openEditor(model));
    row.querySelector('[data-action="toggle"]').addEventListener("click", () => openAction(model, model.is_active ? "invalidate" : "restore"));
    row.querySelector('[data-action="delete"]').addEventListener("click", () => openAction(model, "delete"));
    return row;
  }

  function setupStaticOptions() {
    const providers = Array.isArray(state.options.providers) ? state.options.providers : [];
    setOptions(elements.form.elements.model_type, modelTypes, (value) => value);
    setOptions(elements.form.elements.lifecycle_status, lifecycleValues, (value) => statusLabels[value] || value);
    setOptions(elements.form.elements.weight_access, weightValues, (value) => value);
    setOptions(elements.form.elements.id_type, idTypes, (value) => value);
    setOptions(elements.form.elements.offering_status, lifecycleValues, (value) => statusLabels[value] || value);
    setOptions(elements.form.elements.provider_id, providers.filter((item) => item.is_active), (item) => item.name, (item) => item.id);
    setOptions(elements.provider, providers, (item) => item.name, (item) => item.id, "全部厂商");
  }

  function setOptions(select, items, label, value = (item) => item, placeholder = null) {
    const options = items.map((item) => new Option(label(item), value(item)));
    if (placeholder) options.unshift(new Option(placeholder, ""));
    if (!options.length) {
      const empty = new Option("暂无可用选项", "");
      empty.disabled = true;
      options.push(empty);
    }
    select.replaceChildren(...options);
  }

  function updateFilterSummary() {
    const providerName = elements.provider.selectedOptions[0]?.textContent || "全部厂商";
    const publicationName = elements.publication.selectedOptions[0]?.textContent || "全部状态";
    const hasFilters = Boolean(elements.search.value.trim() || elements.provider.value || elements.publication.value !== "all");
    elements.filterSummary.textContent = `${providerName}，${publicationName}${elements.search.value.trim() ? "，含搜索条件" : ""}`;
    elements.resetFilters.hidden = !hasFilters;
  }

  function resetFilters() {
    elements.search.value = "";
    elements.provider.value = "";
    elements.publication.value = "all";
    state.modelPage.number = 1;
    loadModels();
  }

  function updateProviderFilterSummary() {
    const publicationName = elements.providerPublication.selectedOptions[0]?.textContent || "全部状态";
    const hasFilters = Boolean(elements.providerSearch.value.trim() || elements.providerPublication.value !== "all");
    elements.providerFilterSummary.textContent = `全部厂商，${publicationName}${elements.providerSearch.value.trim() ? "，含搜索条件" : ""}`;
    elements.providerResetFilters.hidden = !hasFilters;
  }

  function resetProviderFilters() {
    elements.providerSearch.value = "";
    elements.providerPublication.value = "all";
    state.providerPage.number = 1;
    loadProviders();
  }

  function loadModelsFromFirstPage() {
    state.modelPage.number = 1;
    loadModels();
  }

  function loadProvidersFromFirstPage() {
    state.providerPage.number = 1;
    loadProviders();
  }

  function refreshRelations(selected = {}) {
    const providerId = elements.form.elements.provider_id.value;
    const families = state.options.families.filter((item) => item.provider_id === providerId);
    const channels = state.options.channels.filter((item) => item.provider_id === providerId);
    const sources = state.options.sources.filter((item) => item.provider_id === providerId);
    setOptions(elements.form.elements.family_id, families, (item) => item.name, (item) => item.id);
    setOptions(elements.form.elements.channel_id, channels, (item) => item.name, (item) => item.id);
    setOptions(elements.form.elements.source_id, sources, (item) => item.name, (item) => item.id);
    if (selected.family_id) elements.form.elements.family_id.value = selected.family_id;
    if (selected.channel_id) elements.form.elements.channel_id.value = selected.channel_id;
    if (selected.source_id) elements.form.elements.source_id.value = selected.source_id;
  }

  function openEditor(model = null) {
    state.editing = model;
    elements.form.reset();
    elements.formError.hidden = true;
    elements.editorTitle.textContent = model ? "编辑模型版本" : "新增模型版本";
    elements.save.textContent = model ? "保存变更" : "创建模型";
    if (model) {
      for (const [name, value] of Object.entries(model)) {
        const field = elements.form.elements.namedItem(name);
        if (field && !["input_modalities", "output_modalities"].includes(name)) field.value = value ?? "";
      }
      elements.form.elements.input_modalities.value = model.input_modalities.join(", ");
      elements.form.elements.output_modalities.value = model.output_modalities.join(", ");
      elements.form.elements.api_model_id.value = model.offering?.api_model_id || "";
      elements.form.elements.id_type.value = model.offering?.id_type || "fixed";
      elements.form.elements.offering_status.value = model.offering?.status || "active";
      refreshRelations({
        family_id: model.family_id,
        channel_id: model.offering?.channel_id,
        source_id: sourceForProvider(model.provider_id)?.id
      });
    } else {
      elements.form.elements.model_type.value = "unknown";
      elements.form.elements.lifecycle_status.value = "active";
      elements.form.elements.weight_access.value = "unknown";
      elements.form.elements.id_type.value = "fixed";
      elements.form.elements.offering_status.value = "active";
      refreshRelations();
    }
    elements.editor.showModal();
  }

  function sourceForProvider(providerId) {
    return state.options.sources.find((item) => item.provider_id === providerId);
  }

  function formPayload() {
    const data = new FormData(elements.form);
    const numberOrNull = (name) => data.get(name) ? Number(data.get(name)) : null;
    const list = (name) => String(data.get(name) || "").split(",").map((item) => item.trim().toLowerCase()).filter(Boolean);
    return {
      provider_id: data.get("provider_id"), family_id: data.get("family_id"), source_id: data.get("source_id"), channel_id: data.get("channel_id"),
      external_id: data.get("external_id"), slug: data.get("slug"), display_name: data.get("display_name"), version_name: data.get("version_name"),
      description: data.get("description") || null, release_date: data.get("release_date") || null, lifecycle_status: data.get("lifecycle_status"), model_type: data.get("model_type"),
      context_window: numberOrNull("context_window"), max_output_tokens: numberOrNull("max_output_tokens"), total_parameters: numberOrNull("total_parameters"), active_parameters: numberOrNull("active_parameters"), input_modalities: list("input_modalities"), output_modalities: list("output_modalities"),
      weight_access: data.get("weight_access"), license_name: data.get("license_name") || null, offering_id: state.editing?.offering?.id || null,
      api_model_id: data.get("api_model_id"), id_type: data.get("id_type"), offering_status: data.get("offering_status"), reason: data.get("reason")
    };
  }

  function openProviderEditor(provider = null) {
    state.providerEditing = provider;
    elements.providerForm.reset();
    elements.providerFormError.hidden = true;
    elements.providerEditorTitle.textContent = provider ? "编辑厂商" : "新增厂商";
    elements.providerSave.textContent = provider ? "保存变更" : "创建厂商";
    const slug = elements.providerForm.elements.slug;
    slug.readOnly = Boolean(provider);
    if (provider) {
      for (const name of ["name", "slug", "website_url", "headquarters", "description"]) {
        elements.providerForm.elements[name].value = provider[name] || "";
      }
      elements.providerForm.elements.brand_color.value = provider.brand_color;
      elements.providerForm.elements.brand_color_text.value = provider.brand_color;
    } else {
      elements.providerForm.elements.brand_color.value = "#147d64";
      elements.providerForm.elements.brand_color_text.value = "#147d64";
    }
    elements.providerEditor.showModal();
  }

  function providerPayload() {
    const data = new FormData(elements.providerForm);
    return {
      slug: data.get("slug"),
      name: data.get("name"),
      website_url: data.get("website_url"),
      headquarters: data.get("headquarters") || null,
      brand_color: data.get("brand_color_text"),
      description: data.get("description") || null,
      reason: data.get("reason")
    };
  }

  async function refreshAdminOptions() {
    state.options = await api("/options");
    setupStaticOptions();
  }

  function openAction(entity, type, resource = "models") {
    state.action = { entity, type, resource };
    elements.actionForm.reset();
    elements.actionError.hidden = true;
    const name = resource === "providers" ? entity.name : entity.display_name;
    const noun = resource === "providers" ? "厂商" : "模型";
    const labels = {
      invalidate: ["设为无效", `“${name}”将从公开目录中隐藏，但可随时恢复。`, "确认无效"],
      restore: ["恢复发布", `“${name}”将重新出现在公开目录中。`, "确认恢复"],
      delete: ["永久删除", resource === "providers" ? `仅无关联数据的厂商可删除。“${name}”的审计事件会保留。` : `“${name}”及其提供项和字段证据将被永久删除，审计事件会保留。`, `删除${noun}`]
    }[type];
    elements.actionTitle.textContent = labels[0];
    elements.actionDescription.textContent = labels[1];
    elements.actionConfirm.textContent = labels[2];
    elements.actionConfirm.className = type === "delete" ? "danger-button" : "primary-button";
    elements.actionDialog.showModal();
  }

  async function submitAction() {
    const { entity, type, resource } = state.action;
    const path = type === "delete" ? `/${resource}/${entity.id}` : `/${resource}/${entity.id}/${type}`;
    try {
      await api(path, {
        method: type === "delete" ? "DELETE" : "POST",
        body: JSON.stringify({ reason: elements.actionReason.value.trim() })
      });
      elements.actionDialog.close();
      notify(type === "delete" ? "记录已删除" : type === "restore" ? "记录已恢复" : "记录已设为无效");
      if (resource === "providers") {
        await refreshAdminOptions();
        await loadProviders();
      } else {
        await loadModels();
      }
    } catch (error) {
      elements.actionError.textContent = error.message;
      elements.actionError.hidden = false;
    }
  }

  function notify(message) {
    elements.toast.textContent = message;
    elements.toast.hidden = false;
    window.clearTimeout(notify.timer);
    notify.timer = window.setTimeout(() => { elements.toast.hidden = true; }, 2600);
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
  }

  elements.authDialog.addEventListener("cancel", (event) => event.preventDefault());
  elements.authForm.addEventListener("submit", (event) => {
    event.preventDefault();
    authenticate(elements.adminKey.value);
  });
  elements.lock.addEventListener("click", lock);
  elements.tabs.forEach((tab) => tab.addEventListener("click", () => setView(tab.dataset.view)));
  elements.create.addEventListener("click", () => state.view === "providers" ? openProviderEditor() : openEditor());
  elements.retry.addEventListener("click", loadModels);
  elements.resetFilters.addEventListener("click", resetFilters);
  elements.search.addEventListener("input", () => {
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(loadModelsFromFirstPage, 240);
  });
  elements.provider.addEventListener("change", loadModelsFromFirstPage);
  elements.publication.addEventListener("change", loadModelsFromFirstPage);
  elements.sort.addEventListener("change", loadModelsFromFirstPage);
  elements.modelPagePrevious.addEventListener("click", () => {
    if (!state.modelPage.has_previous) return;
    state.modelPage.number -= 1;
    loadModels();
  });
  elements.modelPageNext.addEventListener("click", () => {
    if (!state.modelPage.has_next) return;
    state.modelPage.number += 1;
    loadModels();
  });
  elements.providerRetry.addEventListener("click", loadProviders);
  elements.providerResetFilters.addEventListener("click", resetProviderFilters);
  elements.providerSearch.addEventListener("input", () => {
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(loadProvidersFromFirstPage, 240);
  });
  elements.providerPublication.addEventListener("change", loadProvidersFromFirstPage);
  elements.providerSort.addEventListener("change", loadProvidersFromFirstPage);
  elements.providerPagePrevious.addEventListener("click", () => {
    if (!state.providerPage.has_previous) return;
    state.providerPage.number -= 1;
    loadProviders();
  });
  elements.providerPageNext.addEventListener("click", () => {
    if (!state.providerPage.has_next) return;
    state.providerPage.number += 1;
    loadProviders();
  });
  elements.form.elements.provider_id.addEventListener("change", () => refreshRelations());
  elements.editorClose.addEventListener("click", () => elements.editor.close());
  elements.cancel.addEventListener("click", () => elements.editor.close());
  elements.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    elements.save.disabled = true;
    elements.formError.hidden = true;
    try {
      const path = state.editing ? `/models/${state.editing.id}` : "/models";
      await api(path, { method: state.editing ? "PUT" : "POST", body: JSON.stringify(formPayload()) });
      elements.editor.close();
      notify(state.editing ? "模型信息已更新" : "模型版本已创建");
      await loadModels();
    } catch (error) {
      elements.formError.textContent = error.message;
      elements.formError.hidden = false;
    } finally {
      elements.save.disabled = false;
    }
  });
  elements.providerEditorClose.addEventListener("click", () => elements.providerEditor.close());
  elements.providerCancel.addEventListener("click", () => elements.providerEditor.close());
  elements.providerForm.elements.brand_color.addEventListener("input", (event) => {
    elements.providerForm.elements.brand_color_text.value = event.target.value;
  });
  elements.providerForm.elements.brand_color_text.addEventListener("input", (event) => {
    if (/^#[0-9a-fA-F]{6}$/.test(event.target.value)) {
      elements.providerForm.elements.brand_color.value = event.target.value;
    }
  });
  elements.providerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    elements.providerSave.disabled = true;
    elements.providerFormError.hidden = true;
    try {
      const path = state.providerEditing ? `/providers/${state.providerEditing.id}` : "/providers";
      await api(path, {
        method: state.providerEditing ? "PUT" : "POST",
        body: JSON.stringify(providerPayload())
      });
      elements.providerEditor.close();
      notify(state.providerEditing ? "厂商信息已更新" : "厂商已创建");
      await refreshAdminOptions();
      await loadProviders();
    } catch (error) {
      elements.providerFormError.textContent = error.message;
      elements.providerFormError.hidden = false;
    } finally {
      elements.providerSave.disabled = false;
    }
  });
  elements.actionCancel.addEventListener("click", () => elements.actionDialog.close());
  elements.actionForm.addEventListener("submit", (event) => { event.preventDefault(); submitAction(); });

  setAuthenticated(Boolean(state.key));
  if (state.key) authenticate(state.key); else elements.authDialog.showModal();
})();
