(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);

  const REGION_LABELS = {
    "north-america": "北美",
    asia: "亚洲",
    europe: "欧洲",
    "middle-east": "中东",
    other: "其他地区",
  };

  const COUNTRY_PROFILES = {
    "United States": { label: "美国", region: "north-america" },
    Canada: { label: "加拿大", region: "north-america" },
    China: { label: "中国", region: "asia" },
    France: { label: "法国", region: "europe" },
    Israel: { label: "以色列", region: "middle-east" },
  };

  let providers = [];
  let activeRegion = "all";
  let searchTimer;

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

  async function loadProviders() {
    $("#registry-error").hidden = true;
    $("#registry-empty").hidden = true;
    $("#provider-registry").setAttribute("aria-busy", "true");
    setFiltersDisabled(true);
    renderSkeletons();
    try {
      const response = await fetch("/v1/providers?limit=50", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(await readError(response));
      const payload = await response.json();
      providers = payload.data;
      renderOverview();
      renderRegionFilters();
      updateCountryOptions();
      renderList();
      setFiltersDisabled(false);
    } catch (error) {
      $("#provider-registry").replaceChildren();
      $("#registry-error-message").textContent = error.message || "请稍后重试。";
      $("#registry-error").hidden = false;
      $("#registry-count").textContent = "读取失败";
    } finally {
      $("#provider-registry").setAttribute("aria-busy", "false");
    }
  }

  function setFiltersDisabled(disabled) {
    $("#registry-search").disabled = disabled;
    $("#country-filter").disabled = disabled;
  }

  function renderSkeletons() {
    $("#provider-registry").innerHTML = '<div class="provider-row-skeleton"></div>'.repeat(5);
  }

  function renderOverview() {
    const countries = new Set(providers.map((provider) => provider.headquarters).filter(Boolean));
    const regions = new Set(providers.map((provider) => regionFor(provider.headquarters)));
    $("#overview-providers").textContent = providers.length;
    $("#overview-countries").textContent = countries.size;
    $("#overview-regions").textContent = regions.size;
  }

  function renderRegionFilters() {
    const counts = new Map();
    providers.forEach((provider) => {
      const region = regionFor(provider.headquarters);
      counts.set(region, (counts.get(region) || 0) + 1);
    });

    const regions = ["all", ...Object.keys(REGION_LABELS).filter((region) => counts.has(region))];
    const buttons = regions.map((region) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "region-filter";
      button.dataset.region = region;
      button.setAttribute("aria-pressed", String(region === activeRegion));
      button.innerHTML = `<span>${region === "all" ? "全部地区" : REGION_LABELS[region]}</span><strong>${region === "all" ? providers.length : counts.get(region)}</strong>`;
      button.addEventListener("click", () => selectRegion(region));
      return button;
    });
    $("#region-filters").replaceChildren(...buttons);
  }

  function selectRegion(region) {
    activeRegion = region;
    $("#region-filters").querySelectorAll(".region-filter").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.region === activeRegion));
    });
    updateCountryOptions();
    renderList();
  }

  function updateCountryOptions() {
    const select = $("#country-filter");
    const previous = select.value;
    const available = [...new Set(
      providers
        .filter((provider) => activeRegion === "all" || regionFor(provider.headquarters) === activeRegion)
        .map((provider) => provider.headquarters)
        .filter(Boolean)
    )].sort((left, right) => localizeCountry(left).localeCompare(localizeCountry(right), "zh-CN"));

    const options = [new Option("全部国家", "all")];
    available.forEach((country) => options.push(new Option(localizeCountry(country), country)));
    select.replaceChildren(...options);
    select.value = available.includes(previous) ? previous : "all";
  }

  function renderList() {
    const query = $("#registry-search").value.trim().toLowerCase();
    const country = $("#country-filter").value;
    const filtered = providers.filter((provider) => {
      const region = regionFor(provider.headquarters);
      const matchesRegion = activeRegion === "all" || region === activeRegion;
      const matchesCountry = country === "all" || provider.headquarters === country;
      const haystack = [
        provider.name,
        provider.slug,
        localizeCountry(provider.headquarters),
        REGION_LABELS[region],
        provider.description,
      ].join(" ").toLowerCase();
      return matchesRegion && matchesCountry && (!query || haystack.includes(query));
    });

    const hasFilters = Boolean(query) || activeRegion !== "all" || country !== "all";
    $("#registry-count").textContent = hasFilters
      ? `显示 ${filtered.length} / ${providers.length} 家`
      : `共 ${providers.length} 家厂商`;
    $("#registry-reset").hidden = !hasFilters;
    $("#registry-empty").hidden = filtered.length !== 0;
    $("#provider-registry").replaceChildren(...filtered.map(providerRow));
  }

  function providerRow(provider) {
    const country = localizeCountry(provider.headquarters);
    const region = REGION_LABELS[regionFor(provider.headquarters)];
    const link = document.createElement("a");
    link.className = "provider-entry";
    link.href = `/providers/${encodeURIComponent(provider.slug)}`;
    link.innerHTML = `
      <span class="provider-entry-logo" aria-hidden="true">
        <span class="provider-entry-initials">${escapeHtml(initials(provider.name))}</span>
        <img class="provider-entry-logo-image" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" hidden>
      </span>
      <span class="provider-entry-content">
        <span class="provider-entry-title-line">
          <span class="provider-entry-name">${escapeHtml(provider.name)}</span>
          <span class="provider-entry-location">${escapeHtml(country)} / ${escapeHtml(region)}</span>
        </span>
        <span class="provider-entry-summary">${escapeHtml(provider.description || `${provider.name} 官方模型目录与版本元数据。`)}</span>
      </span>
      <span class="provider-entry-data">
        <span class="provider-entry-models"><strong>${provider.model_count}</strong><small>收录版本</small></span>
        <span class="provider-entry-verified"><strong>${formatDate(provider.last_verified_at)}</strong><small>最近核验</small></span>
      </span>
      <span class="provider-entry-arrow" aria-hidden="true">↗</span>`;
    loadProviderLogo(link, provider);
    return link;
  }

  function loadProviderLogo(link, provider) {
    const image = link.querySelector(".provider-entry-logo-image");
    const candidates = [provider.logo_url];
    candidates.push(officialFavicon(provider.website_url));
    const urls = [...new Set(candidates.filter(isSafeLogoUrl))];
    let index = 0;

    image.addEventListener("load", () => {
      image.parentElement.classList.add("has-image");
    });
    image.addEventListener("error", () => {
      if (index < urls.length) image.src = urls[index++];
    });
    if (urls.length) {
      image.hidden = false;
      image.src = urls[index++];
    }
  }

  function officialFavicon(websiteUrl) {
    try {
      const url = new URL(websiteUrl);
      if (url.protocol !== "https:") return null;
      return `${url.origin}/favicon.ico`;
    } catch (_) {
      return null;
    }
  }

  function isSafeLogoUrl(value) {
    const url = String(value || "");
    return url.startsWith("/static/provider-logos/") || /^https:\/\//i.test(url);
  }

  function resetFilters() {
    clearTimeout(searchTimer);
    $("#registry-search").value = "";
    activeRegion = "all";
    renderRegionFilters();
    updateCountryOptions();
    $("#country-filter").value = "all";
    renderList();
  }

  $("#registry-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(renderList, 140);
  });
  $("#country-filter").addEventListener("change", renderList);
  $("#registry-reset").addEventListener("click", resetFilters);
  $("#registry-empty-reset").addEventListener("click", resetFilters);
  $("#registry-retry").addEventListener("click", loadProviders);

  async function readError(response) {
    try {
      const payload = await response.json();
      return payload.error?.message || `请求失败 (${response.status})`;
    } catch (_) {
      return `请求失败 (${response.status})`;
    }
  }

  function formatDate(value) {
    if (!value) return "-";
    const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
    return Number.isNaN(date.getTime())
      ? "-"
      : new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "UTC" })
          .format(date)
          .replaceAll("/", ".");
  }

  function initials(name) {
    return name
      .split(/\s+/)
      .map((part) => part[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();
  }

  function regionFor(country) {
    return COUNTRY_PROFILES[country]?.region || "other";
  }

  function localizeCountry(value) {
    return COUNTRY_PROFILES[value]?.label || value || "全球";
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
  }

  setupTheme();
  loadProviders();
})();
