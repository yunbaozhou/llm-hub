// Runs the browser engine on shared cases and prints the results as JSON.
const fs = require("fs");
const E = require("../src/llm_hub/static/engine.js");
const { catalog, cases } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const M = catalog.models;
const T = catalog.today;
const out = cases.map((item) => {
  switch (item.kind) {
    case "decide":
      return E.decide(M, item.wanted, T, item.priority, item.constraints, item.workload);
    case "rank":
      return E.rank(M, item.wanted, item.constraints).map((entry) => [entry.model.slug, entry.weight]);
    case "cost":
      return E.costTable(M, item.workload, T, item.wanted).map((row) => [row.model.slug, row.cost]);
    case "task":
      return E.interpretTask(item.text, catalog.task_keywords);
    case "route":
      return E.route(M, item.models, item.wanted, T, item.priority, item.constraints, item.workload, item.diversify, item.endpoints, item.observed);
    case "team":
      return E.planTeam(M, catalog.roles, T, item.constraints, null, item.priority);
    case "check":
      return E.check(M, item.model, T);
    case "review":
      return E.review(M, item.models, T, item.changes, item.since);
    case "lifecycle":
      return E.lifecycleCalendar(M, T);
    default:
      throw new Error(item.kind);
  }
});
process.stdout.write(JSON.stringify(out));
