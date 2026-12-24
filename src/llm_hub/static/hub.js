(() => {
  "use strict";

  const base = document.body.dataset.base || "";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const store = {
    get(key, fallback) {
      try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (_) { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* private mode */ }
    },
  };

  // Theme: follow the system until the reader chooses.
  const saved = store.get("llm-hub-theme", null);
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme-toggle")?.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    store.set("llm-hub-theme", next);
  });

  // Copy buttons confirm with the same verb they were pressed with.
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy]");
    if (!button) return;
    const label = button.textContent;
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "已复制";
    } catch (_) {
      button.textContent = "复制失败，请手动选择";
    }
    setTimeout(() => { button.textContent = label; }, 1600);
  });

  // Finder: selecting a strength or constraint refreshes results in place.
  const finder = $("#finder-form");
  finder?.addEventListener("change", () => {
    const query = new URLSearchParams(new FormData(finder));
    for (const [key, value] of [...query]) if (!value) query.delete(key);
    location.assign(`${base}/${query.size ? `?${query}` : ""}#results`);
  });

  // Compare tray: up to four models, kept across pages.
  const MAX = 4;
  const tray = $("#compare-tray");
  const picked = () => store.get("llm-hub-compare", []);
  function renderTray() {
    const items = picked();
    $$("[data-compare]").forEach((button) => {
      const on = items.some((item) => item.slug === button.dataset.compare);
      button.setAttribute("aria-pressed", String(on));
      button.textContent = on ? "已选" : button.closest(".profile-actions") ? "加入对比" : "对比";
    });
    if (!tray) return;
    tray.hidden = items.length === 0 || document.body.dataset.page === "compare";
    $("#tray-count").textContent = items.length;
    $("#tray-list").replaceChildren(...items.map((item) => {
      const entry = document.createElement("li");
      entry.textContent = item.name;
      return entry;
    }));
    $("#tray-go").href = `${base}/compare?models=${items.map((item) => item.slug).join(",")}`;
  }
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-compare]");
    if (!button) return;
    let items = picked();
    if (items.some((item) => item.slug === button.dataset.compare)) {
      items = items.filter((item) => item.slug !== button.dataset.compare);
    } else if (items.length < MAX) {
      items.push({ slug: button.dataset.compare, name: button.dataset.name });
    } else {
      button.textContent = `最多 ${MAX} 个`;
      setTimeout(renderTray, 1400);
      return;
    }
    store.set("llm-hub-compare", items);
    renderTray();
  });
  $("#tray-clear")?.addEventListener("click", () => { store.set("llm-hub-compare", []); renderTray(); });
  renderTray();

  // Compare page: add and remove models, then reload with the new set.
  const compareForm = $("#compare-form");
  if (compareForm) {
    const field = $("#compare-models");
    const current = () => field.value.split(",").filter(Boolean);
    const go = (slugs) => { location.assign(`${base}/compare${slugs.length ? `?models=${slugs.join(",")}` : ""}`); };
    $("#compare-add").addEventListener("change", (event) => {
      const slugs = current();
      if (event.target.value && !slugs.includes(event.target.value) && slugs.length < MAX) go([...slugs, event.target.value]);
    });
    compareForm.addEventListener("click", (event) => {
      const remove = event.target.closest("[data-remove]");
      if (!remove) return;
      const kept = $$("#compare-selected li").map((item) => item.dataset.slug).filter((slug) => slug !== remove.dataset.remove);
      go(kept);
    });
  }

  // Developers console: send a GET request and show the JSON.
  const consoleForm = $("#console-form");
  if (consoleForm) {
    const path = $("#console-path");
    const status = $("#console-status");
    const output = $("#console-output");
    async function send() {
      if (!path.value.startsWith("/v1/")) {
        status.textContent = "路径需要以 /v1/ 开头。";
        return;
      }
      status.textContent = "请求中…";
      const started = performance.now();
      try {
        const response = await fetch(base + path.value, { headers: { Accept: "application/json" } });
        const body = await response.json();
        output.textContent = JSON.stringify(body, null, 2);
        status.textContent = `${response.status} ${response.ok ? "成功" : "失败"}，用时 ${Math.round(performance.now() - started)} 毫秒`;
      } catch (error) {
        status.textContent = "请求没有发出去。检查服务是否在运行，然后重新发送。";
      }
    }
    consoleForm.addEventListener("submit", (event) => { event.preventDefault(); send(); });
    $$("[data-path]").forEach((button) => button.addEventListener("click", () => { path.value = button.dataset.path; send(); }));
  }
})();
