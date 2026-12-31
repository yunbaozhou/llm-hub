// Runs the browser brief wording on shared cases and prints the results as JSON.
const fs = require("fs");
const B = require("../src/llm_hub/static/briefs.js");
const { texts, dimensions, cases } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = cases.map((item) => {
  if (item.kind === "cliffs") return B.cliffMessages(item.cliffs, texts, item.lang);
  if (item.kind === "review") return B.reviewLines(item.result, texts, item.lang);
  if (item.kind === "route") {
    const steps = [item.result.primary, ...item.result.fallbacks].filter(Boolean);
    return {
      why: steps.map((step) => B.routeWhy(step, texts, item.lang)),
      warnings: item.result.warnings.map((warning) => B.routeWarning(warning, texts, item.lang)),
      excluded: item.result.excluded.map((entry) => B.routeExcluded(entry, texts, item.lang)),
    };
  }
  return B.migrationLines(item.migration, texts, dimensions, item.lang);
});
process.stdout.write(JSON.stringify(out));
