(() => {
  "use strict";

  const filters = document.querySelector("#filters");
  const query = document.querySelector("#query");
  const provider = document.querySelector("#provider");
  const rows = [...document.querySelectorAll(".model-row")].map((row) => ({
    row,
    text: row.querySelector(".model-identity").textContent.toLowerCase(),
  }));

  function filter() {
    const term = query.value.trim().toLowerCase();
    let count = 0;
    for (const { row, text } of rows) {
      row.hidden = (provider.value && row.dataset.provider !== provider.value) || !text.includes(term);
      if (!row.hidden) count++;
    }
    document.querySelector("#count").textContent = count
      ? count + " 个结果" : "没有匹配的模型，试试其他关键词或重置筛选。";
  }

  filters.hidden = false;
  filters.addEventListener("input", filter);
  filters.addEventListener("reset", () => requestAnimationFrame(filter));
  filters.addEventListener("submit", (event) => event.preventDefault());
  filter();
})();
