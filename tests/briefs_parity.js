// Runs the browser brief wording on shared cases and prints the results as JSON.
const fs = require("fs");
const B = require("../src/llm_hub/static/briefs.js");
const { texts, dimensions, cases } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = cases.map((item) =>
  item.kind === "cliffs" ? B.cliffMessages(item.cliffs, texts, item.lang) : B.migrationLines(item.migration, texts, dimensions, item.lang)
);
process.stdout.write(JSON.stringify(out));
