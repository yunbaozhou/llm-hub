(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const origin = window.location.origin;

  const commonPagination = [
    { name: "limit", label: "每页数量", type: "number", value: "50", min: "1", max: "100", hint: "1 至 100" },
    { name: "cursor", label: "分页游标", type: "text", placeholder: "上一页返回的 next_cursor", hint: "留空读取第一页" },
  ];

  const endpoints = [
    {
      group: "目录资源", key: "providers", title: "获取厂商列表", nav: "厂商", path: "/v1/providers",
      description: "返回已发布的模型开发商及其核验摘要。",
      params: [{ name: "q", label: "搜索", type: "search", placeholder: "名称或简介" }, ...commonPagination],
    },
    {
      group: "目录资源", key: "provider", title: "获取厂商详情", nav: "厂商详情", path: "/v1/providers/{provider_slug}",
      description: "返回指定厂商的模型版本、可用渠道及来源核验信息。",
      params: [{ name: "provider_slug", label: "厂商 Slug", type: "text", value: "openai", path: true, required: true }],
    },
    {
      group: "目录资源", key: "channels", title: "获取可用渠道", nav: "可用渠道", path: "/v1/channels",
      description: "查询模型的原生 API、云平台或聚合渠道。",
      params: [{ name: "provider", label: "厂商 Slug", type: "text", placeholder: "例如 openai" }, ...commonPagination],
    },
    {
      group: "目录资源", key: "families", title: "获取模型家族", nav: "模型家族", path: "/v1/model-families",
      description: "按厂商查询模型产品线与版本数量。",
      params: [{ name: "provider", label: "厂商 Slug", type: "text", placeholder: "例如 anthropic" }, ...commonPagination],
    },
    {
      group: "模型数据", key: "models", title: "查询模型版本", nav: "模型版本", path: "/v1/model-versions",
      description: "组合厂商、模型能力、渠道特性、模态与发布日期筛选已发布模型。",
      params: [
        { name: "q", label: "搜索", type: "search", placeholder: "模型、家族或 API ID" },
        { name: "provider", label: "厂商 Slug", type: "text", placeholder: "例如 google" },
        { name: "family", label: "家族 Slug", type: "text", placeholder: "例如 gemini" },
        { name: "channel", label: "渠道 Slug", type: "text", placeholder: "渠道标识" },
        { name: "status", label: "生命周期", type: "select", options: [["", "全部状态"], ["active", "active"], ["preview", "preview"], ["deprecated", "deprecated"], ["retired", "retired"]] },
        { name: "model_type", label: "模型类型", type: "select", options: [["", "全部类型"], ["generative", "generative"], ["embedding", "embedding"], ["reranker", "reranker"], ["moderation", "moderation"]] },
        { name: "capability", label: "模型能力", type: "select", options: [["", "全部能力"], ["reasoning", "reasoning"], ["multilingual", "multilingual"]] },
        { name: "offering_feature", label: "渠道特性", type: "select", options: [["", "全部特性"], ["tool_calling", "tool_calling"], ["structured_output", "structured_output"], ["streaming", "streaming"], ["batch", "batch"]] },
        { name: "input_modality", label: "输入模态", type: "select", options: [["", "全部模态"], ["text", "text"], ["image", "image"], ["audio", "audio"], ["video", "video"]] },
        { name: "output_modality", label: "输出模态", type: "select", options: [["", "全部模态"], ["text", "text"], ["image", "image"], ["audio", "audio"], ["video", "video"]] },
        { name: "weight_access", label: "权重访问", type: "select", options: [["", "全部状态"], ["open", "open"], ["restricted", "restricted"], ["closed", "closed"], ["unknown", "unknown"]] },
        { name: "use_case", label: "使用场景", type: "text", placeholder: "支持逗号分隔" },
        { name: "released_after", label: "发布起始日", type: "date" },
        { name: "released_before", label: "发布截止日", type: "date" },
        { name: "sort", label: "排序", type: "select", value: "-release_date", options: [["-release_date", "最新发布"], ["release_date", "最早发布"], ["-first_seen_at", "最近发现"], ["display_name", "名称 A-Z"]] },
        { ...commonPagination[0], value: "20" },
        commonPagination[1],
      ],
    },
    {
      group: "模型数据", key: "model", title: "获取模型详情", nav: "模型详情", path: "/v1/model-versions/{model_id}",
      description: "读取单个模型版本及字段证据、别名和生命周期历史。",
      params: [{ name: "model_id", label: "模型 ID", type: "text", placeholder: "输入模型 UUID", path: true, required: true }],
    },
    {
      group: "模型数据", key: "offerings", title: "获取提供项", nav: "提供项", path: "/v1/offerings",
      description: "查询服务渠道暴露的实际 API 模型标识。",
      params: [
        { name: "channel", label: "渠道 Slug", type: "text", placeholder: "渠道标识" },
        { name: "status", label: "状态", type: "select", options: [["", "全部状态"], ["active", "active"], ["preview", "preview"], ["deprecated", "deprecated"], ["retired", "retired"]] },
        { ...commonPagination[0], value: "20" }, commonPagination[1],
      ],
    },
    {
      group: "增量与状态", key: "changes", title: "获取增量变更", nav: "变更事件", path: "/v1/changes",
      description: "按时间增量读取新模型、生命周期与关键字段变化。",
      params: [
        { name: "since", label: "起始时间", type: "datetime-local", hint: "ISO 8601 时间" },
        { name: "event_type", label: "事件类型", type: "text", placeholder: "例如 model_discovered" },
        { ...commonPagination[0], value: "20" }, commonPagination[1],
      ],
    },
    {
      group: "增量与状态", key: "health", title: "获取服务状态", nav: "服务状态", path: "/v1/health",
      description: "返回目录版本、数据规模与最近核验时间。", params: [],
    },
  ];

  let activeEndpoint = endpoints[0];
  let activeLanguage = "curl";
  let responseBody = "";
  let responseHeaders = "";
  let activeResponseTab = "body";

  function setupTheme() {
    const saved = localStorage.getItem("llm-hub-theme");
    if (saved) document.documentElement.dataset.theme = saved;
    $("#theme-toggle").addEventListener("click", () => {
      const dark = document.documentElement.dataset.theme === "dark" ||
        (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
      const next = dark ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("llm-hub-theme", next);
    });
  }

  function renderEndpointList() {
    const list = $("#endpoint-list");
    list.replaceChildren();
    let currentGroup = "";
    endpoints.forEach((endpoint) => {
      if (endpoint.group !== currentGroup) {
        currentGroup = endpoint.group;
        const heading = document.createElement("p");
        heading.className = "endpoint-group-label";
        heading.textContent = currentGroup;
        list.append(heading);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = `endpoint-item${endpoint.key === activeEndpoint.key ? " is-active" : ""}`;
      button.dataset.endpoint = endpoint.key;
      button.innerHTML = `<span>GET</span><strong>${escapeHtml(endpoint.nav)}</strong>`;
      button.addEventListener("click", () => selectEndpoint(endpoint.key));
      list.append(button);
    });
  }

  function selectEndpoint(key) {
    activeEndpoint = endpoints.find((endpoint) => endpoint.key === key) || endpoints[0];
    $("#selected-path").textContent = activeEndpoint.path;
    $("#request-title").textContent = activeEndpoint.title;
    $("#request-description").textContent = activeEndpoint.description;
    renderEndpointList();
    renderParameters();
    updateRequestPreview();
  }

  function renderParameters() {
    const fields = $("#parameter-fields");
    fields.replaceChildren();
    if (!activeEndpoint.params.length) {
      const empty = document.createElement("p");
      empty.className = "no-parameters";
      empty.textContent = "此端点无需参数。";
      fields.append(empty);
      return;
    }
    activeEndpoint.params.forEach((parameter) => {
      const label = document.createElement("label");
      label.className = "api-field";
      label.htmlFor = `param-${parameter.name}`;
      const labelText = document.createElement("span");
      labelText.className = "api-field-label";
      labelText.innerHTML = `${escapeHtml(parameter.label)}${parameter.required ? " <em>必填</em>" : ""}`;
      let control;
      if (parameter.type === "select") {
        control = document.createElement("select");
        parameter.options.forEach(([value, text]) => control.add(new Option(text, value)));
      } else {
        control = document.createElement("input");
        control.type = parameter.type;
        if (parameter.placeholder) control.placeholder = parameter.placeholder;
        if (parameter.min) control.min = parameter.min;
        if (parameter.max) control.max = parameter.max;
      }
      control.id = `param-${parameter.name}`;
      control.name = parameter.name;
      control.value = parameter.value || "";
      control.required = Boolean(parameter.required);
      control.dataset.path = parameter.path ? "true" : "false";
      control.addEventListener("input", updateRequestPreview);
      label.append(labelText, control);
      if (parameter.hint) {
        const hint = document.createElement("small");
        hint.textContent = parameter.hint;
        label.append(hint);
      }
      fields.append(label);
    });
  }

  function buildRequestPath() {
    let path = activeEndpoint.path;
    const query = new URLSearchParams();
    activeEndpoint.params.forEach((parameter) => {
      const control = $(`#param-${parameter.name}`);
      const value = control ? control.value.trim() : "";
      if (parameter.path) {
        path = path.replace(`{${parameter.name}}`, value ? encodeURIComponent(value) : `{${parameter.name}}`);
      } else if (value) {
        query.set(parameter.name, parameter.type === "datetime-local" ? new Date(value).toISOString() : value);
      }
    });
    const suffix = query.toString();
    return suffix ? `${path}?${suffix}` : path;
  }

  function updateRequestPreview() {
    const path = buildRequestPath();
    $("#request-url").textContent = path;
    $("#code-output").textContent = codeFor(activeLanguage, `${origin}${path}`);
  }

  function codeFor(language, url) {
    const hasKey = Boolean($("#api-key").value.trim());
    if (language === "javascript") {
      const headers = hasKey
        ? `{ "Accept": "application/json", "X-API-Key": apiKey }`
        : `{ "Accept": "application/json" }`;
      return `const response = await fetch("${url}", {\n  headers: ${headers}\n});\n\nconst data = await response.json();`;
    }
    if (language === "python") {
      const headers = hasKey ? `,\n    headers={"X-API-Key": api_key}` : "";
      return `import requests\n\nresponse = requests.get(\n    "${url}"${headers}\n)\nresponse.raise_for_status()\ndata = response.json()`;
    }
    const keyHeader = hasKey ? ` \\\n  -H "X-API-Key: $LLM_HUB_API_KEY"` : "";
    return `curl "${url}" \\\n  -H "Accept: application/json"${keyHeader}`;
  }

  async function runRequest(event) {
    event?.preventDefault();
    if (!$("#request-form").reportValidity()) return;
    if (buildRequestPath().includes("{")) {
      showRequestError("请先填写必填的路径参数。");
      return;
    }
    const button = $("#run-request");
    const started = performance.now();
    button.disabled = true;
    button.querySelector("span").textContent = "请求中";
    $("#response-meta").innerHTML = '<span class="response-loading">正在等待服务响应</span>';
    $("#response-placeholder").hidden = true;
    $("#response-output").hidden = false;
    $("#response-output code").textContent = "读取中…";
    try {
      const headers = { Accept: "application/json" };
      const apiKey = $("#api-key").value.trim();
      if (apiKey) headers["X-API-Key"] = apiKey;
      const response = await fetch(buildRequestPath(), { headers });
      const elapsed = Math.round(performance.now() - started);
      const raw = await response.text();
      try { responseBody = JSON.stringify(JSON.parse(raw), null, 2); } catch { responseBody = raw; }
      responseHeaders = [...response.headers.entries()].map(([name, value]) => `${name}: ${value}`).join("\n");
      $("#response-meta").innerHTML = `<span class="response-status ${response.ok ? "is-success" : "is-error"}">${response.status} ${escapeHtml(response.statusText)}</span><span>${elapsed} ms</span><span>${formatBytes(new Blob([raw]).size)}</span>`;
      $("#copy-response").disabled = false;
      showResponseTab("body");
    } catch (error) {
      showRequestError(error.message || "无法连接到 API 服务。");
    } finally {
      button.disabled = false;
      button.querySelector("span").textContent = "发送请求";
    }
  }

  function showRequestError(message) {
    responseBody = JSON.stringify({ error: { code: "network_error", message } }, null, 2);
    responseHeaders = "";
    $("#response-meta").innerHTML = '<span class="response-status is-error">请求失败</span>';
    $("#response-placeholder").hidden = true;
    $("#response-output").hidden = false;
    $("#copy-response").disabled = false;
    showResponseTab("body");
  }

  function showResponseTab(tab) {
    activeResponseTab = tab;
    $("#body-tab").classList.toggle("is-active", tab === "body");
    $("#headers-tab").classList.toggle("is-active", tab === "headers");
    $("#body-tab").setAttribute("aria-selected", String(tab === "body"));
    $("#headers-tab").setAttribute("aria-selected", String(tab === "headers"));
    $("#response-output code").textContent = tab === "body" ? responseBody : (responseHeaders || "没有可显示的响应头。");
  }

  function resetParameters() {
    activeEndpoint.params.forEach((parameter) => {
      const control = $(`#param-${parameter.name}`);
      if (control) control.value = parameter.value || "";
    });
    updateRequestPreview();
  }

  async function copyText(text, button, successLabel) {
    try {
      await navigator.clipboard.writeText(text);
      const previous = button.textContent;
      button.textContent = successLabel;
      setTimeout(() => { button.textContent = previous; }, 1400);
    } catch {
      button.textContent = "复制失败";
    }
  }

  function formatBytes(bytes) {
    return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));
  }

  function bindEvents() {
    $("#request-form").addEventListener("submit", runRequest);
    $("#reset-params").addEventListener("click", resetParameters);
    $("#api-key").addEventListener("input", updateRequestPreview);
    $("#body-tab").addEventListener("click", () => showResponseTab("body"));
    $("#headers-tab").addEventListener("click", () => showResponseTab("headers"));
    $("#copy-code").addEventListener("click", (event) => copyText($("#code-output").textContent, event.currentTarget, "已复制"));
    $("#copy-response").addEventListener("click", (event) => copyText(activeResponseTab === "body" ? responseBody : responseHeaders, event.currentTarget, "已复制"));
    document.querySelectorAll("[data-language]").forEach((button) => {
      button.addEventListener("click", () => {
        activeLanguage = button.dataset.language;
        document.querySelectorAll("[data-language]").forEach((item) => item.classList.toggle("is-active", item === button));
        updateRequestPreview();
      });
    });
    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") runRequest(event);
    });
  }

  setupTheme();
  renderEndpointList();
  renderParameters();
  bindEvents();
  updateRequestPreview();
  runRequest();
})();
