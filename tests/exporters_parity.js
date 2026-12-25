// Runs the browser exporters on shared cases and prints the results as JSON.
const fs = require("fs");
const X = require("../src/llm_hub/static/exporters.js");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = cases.map((item) => (item.kind === "team" ? X.exportTeam(item.routes, item.target) : X.exportRoute(item.steps, item.target)));
process.stdout.write(JSON.stringify(out));
