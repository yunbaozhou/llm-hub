#!/usr/bin/env node
// llm-hub: pick, route and check large language models from the command line.
import { parseArgs } from "node:util";

import { asOf, CatalogError, catalogSource, currentDate, DEFAULT_CATALOG, loadCatalog } from "./catalog.mjs";
import fs from "node:fs";

import { DoctorError, examine, plan, readEndpoints, renderPlan, renderReport } from "./doctor.mjs";
import { engine, exporters, VERSION } from "./engine.mjs";
import { vocabulary } from "./localize.mjs";
import { LANGUAGES } from "./messages.mjs";
import { renderChanges, renderCheck, renderDecision, renderReview, renderRoute } from "./render.mjs";
import { aggregate, readUsage, renderSavings, savings, SavingsError } from "./savings.mjs";
import { failing, githubAnnotations, scanPaths, summarize, textReport } from "./scan.mjs";
import { checkModel, decideModel, listChanges, reviewModels, routeModels, ToolError } from "./tools.mjs";

const USAGE = `llm-hub ${VERSION}: pick, route and check large language models, with evidence

Usage: llm-hub <command> [options]

Commands
  scan [paths...]        Find model ids in files that are deprecated or retired (default path: .)
    --fail-on <status>       exit 1 when a finding is: retired (default) or deprecated
    --fail-within-days <n>   also exit 1 when a deprecated model retires within n days
    --github                 print GitHub workflow annotations
  check <model-id>       Is this id current, deprecated or retired, and what replaces it?
  decide                 One model for a job, chosen from the whole catalog
  route <id> <id> ...    Order the models you already have: primary first, then fallbacks
    --strength <a,b>         strengths the work needs (decide, route)
    --priority <p>           quality, balanced (default) or budget (decide, route)
    --task <text>            describe the job in words, English or Chinese (decide, route)
    --budget <usd>           leave out models whose monthly cost exceeds this (decide, route)
    --export <target>        also print the order as configuration (route): litellm, openrouter,
                             vercel, portkey, langchain or pydantic-ai
    --endpoint <label=a,b>   which address models are called through (route; repeat per endpoint)
    --same-endpoint          every listed model goes through one endpoint, such as a gateway (route)
    --health <file>          use a report from \`doctor --out\`: leaves out models that did not
                             answer and takes each model's endpoint from it (route)
  brief <id> <id> ...    What needs action among the models you use, and what changed for them
    --since <YYYY-MM-DD>     only changes on or after this date (brief, changes)
    --fail-on-attention      exit 1 when something needs action (brief)
  changes [id ...]       Recent recorded changes: prices, statuses, retirements, new models
  doctor [file] [id ...] Test the models you can call, from this machine, with your own keys.
                         Prints what it would send and the estimated cost; sends only with --run
    --base-url <url>         an OpenAI-compatible endpoint, such as https://gateway.example/v1
    --key-env <NAME>         the environment variable that holds its key (never printed)
    --run                    send the requests
    --max-usd <n>            refuse when the estimate is higher (default 0.10)
    --no-tools, --vision     skip the tool-call probe; add an image probe
    --allow-http             allow plain http to an address on your own network
    --out <file>             save the report as JSON, for \`route --health\`
                         A file lists several endpoints:
                         {"endpoints": [{"name", "base_url", "api_key_env", "models": [...]}]}
  savings <usage-file>   From a usage export (CSV or JSON with model, input and output tokens):
                         what the same work would cost on a model that is no weaker on record
    --days <n>               days the file covers (default 30)
    --model-column, --input-column, --output-column <name>   when the columns are not found
  mcp                    Serve the same answers to an agent: an MCP server over stdio

Options
  --catalog <url|path>   catalog to read: an https URL or a local file. Also env LLM_HUB_CATALOG.
                         Default: ${DEFAULT_CATALOG} (cached for 24 hours)

Environment
  LLM_HUB_API_URL        a service that needs a subscription, such as https://hub.example.com;
                         its catalog is read instead of the default
  LLM_HUB_API_KEY        the subscription key for that service (sent to that address only)
  --lang <en|zh>         language of the output (default en)
  --json                 print JSON instead of text
  -h, --help             show this help
  -v, --version          show the version

Exit codes: 0 fine; 1 scan found what --fail-on or --fail-within-days names, brief found something
that needs action (with --fail-on-attention), or doctor found a model that did not answer;
2 the command could not run.
`;

const OPTIONS = {
  catalog: { type: "string" },
  lang: { type: "string" },
  json: { type: "boolean" },
  github: { type: "boolean" },
  "fail-on": { type: "string" },
  "fail-within-days": { type: "string" },
  strength: { type: "string", multiple: true },
  priority: { type: "string" },
  task: { type: "string" },
  budget: { type: "string" },
  export: { type: "string" },
  endpoint: { type: "string", multiple: true },
  "same-endpoint": { type: "boolean" },
  health: { type: "string" },
  since: { type: "string" },
  "fail-on-attention": { type: "boolean" },
  "base-url": { type: "string" },
  "key-env": { type: "string" },
  name: { type: "string" },
  run: { type: "boolean" },
  "max-usd": { type: "string" },
  "no-tools": { type: "boolean" },
  vision: { type: "boolean" },
  "allow-http": { type: "boolean" },
  out: { type: "string" },
  days: { type: "string" },
  "model-column": { type: "string" },
  "input-column": { type: "string" },
  "output-column": { type: "string" },
  help: { type: "boolean", short: "h" },
  version: { type: "boolean", short: "v" },
};

class UsageError extends Error {}

function print(text) {
  process.stdout.write(`${text}\n`);
}

function oneOf(name, value, allowed) {
  if (value != null && !allowed.includes(value)) {
    throw new UsageError(`${name} must be one of: ${allowed.join(", ")}.`);
  }
  return value;
}

async function loadContext(values) {
  const today = currentDate();
  const { catalog, source } = await loadCatalog(catalogSource(values.catalog));
  // Model pages live beside the published catalog or the service; a local file has none to link to.
  const published = /^(https?:\/\/.+)\/(?:api\/catalog\.json|v1\/catalog)$/.exec(source);
  return { catalog: asOf(catalog, today), source, site: published ? published[1] : null };
}

async function scan(paths, values, lang) {
  const failOn = oneOf("--fail-on", values["fail-on"], ["retired", "deprecated"]) ?? "retired";
  const within = values["fail-within-days"];
  if (within != null && !/^\d+$/.test(within))
    throw new UsageError("--fail-within-days must be a whole number of days.");
  if (values.json && values.github) throw new UsageError("Choose one of --json and --github.");
  const { catalog, source } = await loadContext(values);
  let found;
  try {
    found = scanPaths(paths.length ? paths : ["."], catalog);
  } catch (error) {
    throw new UsageError(error.message);
  }
  const { findings, files } = found;
  const failed = failing(findings, { failOn, failWithinDays: within == null ? null : Number(within) }).length > 0;
  const summary = summarize(findings, files, failed, lang);
  if (values.json) {
    print(JSON.stringify({ today: catalog.today, catalog: source, files_scanned: files, failed, findings }, null, 2));
    process.stderr.write(`${summary}\n`);
  } else {
    const lines = values.github ? githubAnnotations(findings, catalog, lang) : textReport(findings, catalog, lang);
    print([...lines, summary].join("\n"));
  }
  return failed ? 1 : 0;
}

/** check, decide and route: one tool call, printed as text or JSON. */
async function answer(run, render, args, values, lang) {
  const context = await loadContext(values);
  const result = run(context, { ...args, lang });
  print(values.json ? JSON.stringify(result, null, 2) : render(result, vocabulary(context.catalog, lang)));
  return 0;
}

function budget(value) {
  if (value == null) return null;
  if (!/^\d+(\.\d+)?$/.test(value) || Number(value) <= 0) {
    throw new UsageError("--budget must be a positive number of US dollars per month.");
  }
  return Number(value);
}

function selection(values) {
  return {
    strengths: (values.strength || [])
      .flatMap((item) => item.split(","))
      .map((item) => item.trim())
      .filter(Boolean),
    priority: oneOf("--priority", values.priority, engine.PRIORITIES),
    task: values.task,
    max_monthly_usd: budget(values.budget),
  };
}

const SHARED_ENDPOINT = "one endpoint";

/** --endpoint label=a,b (repeatable) and --same-endpoint, as a map from label to ids. */
function endpointsFrom(values, models) {
  const found = {};
  for (const item of values.endpoint || []) {
    const cut = item.indexOf("=");
    const ids = cut > 0 ? item.slice(cut + 1).split(",").map((id) => id.trim()).filter(Boolean) : [];
    if (!ids.length) throw new UsageError("--endpoint is written as label=id,id, for example --endpoint gateway=gpt-6.2-sol,glm-5.3");
    found[item.slice(0, cut).trim()] = ids;
  }
  if (values["same-endpoint"]) found[SHARED_ENDPOINT] = models;
  return Object.keys(found).length ? found : undefined;
}

function readJson(path, what) {
  try {
    return JSON.parse(fs.readFileSync(path, "utf8"));
  } catch (error) {
    throw new UsageError(`${what} ${path} could not be read: ${error.message}`);
  }
}

async function doctor(rest, values, lang) {
  // A first argument ending in .json is the list of endpoints; anything else is a model id.
  const file = rest[0] && /\.json$/i.test(rest[0]) ? rest[0] : null;
  const endpoints = readEndpoints({
    file,
    baseUrl: values["base-url"],
    keyEnv: values["key-env"],
    name: values.name,
    models: file ? [] : rest,
  });
  const limit = values["max-usd"] == null ? 0.1 : Number(values["max-usd"]);
  if (!(limit >= 0)) throw new UsageError("--max-usd must be a number of US dollars.");
  const options = { tools: !values["no-tools"], vision: Boolean(values.vision), allowHttp: Boolean(values["allow-http"]), maxUsd: limit };
  const { catalog } = await loadContext(values);
  if (!values.run) {
    const outline = plan(catalog, endpoints, options);
    print(values.json ? JSON.stringify(outline, null, 2) : renderPlan(outline, lang));
    return 0;
  }
  const report = await examine(catalog, endpoints, options);
  if (values.out) fs.writeFileSync(values.out, `${JSON.stringify(report, null, 2)}\n`);
  print(values.json ? JSON.stringify(report, null, 2) : renderReport(report, lang, values.out));
  return report.results.every((item) => item.ok) ? 0 : 1;
}

async function saving(rest, values, lang) {
  if (rest.length !== 1) throw new UsageError("savings needs one usage file, for example: llm-hub savings usage.csv");
  let text;
  try {
    text = fs.readFileSync(rest[0], "utf8");
  } catch (error) {
    throw new UsageError(`${rest[0]} could not be read: ${error.message}`);
  }
  const days = values.days == null ? 30 : Number(values.days);
  const columns = { model: values["model-column"], input: values["input-column"], output: values["output-column"] };
  const { usage } = aggregate(readUsage(text), columns);
  const { catalog } = await loadContext(values);
  const strengths = (values.strength || []).flatMap((item) => item.split(",")).map((item) => item.trim()).filter(Boolean);
  const result = savings(catalog, usage, { days, strengths });
  print(values.json ? JSON.stringify(result, null, 2) : renderSavings(result, lang));
  return 0;
}

async function mcp(values, lang) {
  let server;
  try {
    server = await import("./mcp.mjs");
  } catch (error) {
    if (error.code !== "ERR_MODULE_NOT_FOUND") throw error;
    throw new UsageError(
      "The mcp command needs the MCP SDK, which is not installed here. Run `npm install` in the llm-hub " +
        "directory, or start it with `npx -y github:yunbaozhou/llm-hub mcp`."
    );
  }
  server.serve(() => loadContext(values), { lang });
  return 0;
}

async function main(argv) {
  let parsed;
  try {
    parsed = parseArgs({ args: argv, options: OPTIONS, allowPositionals: true, strict: true });
  } catch (error) {
    throw new UsageError(error.message);
  }
  const { values, positionals } = parsed;
  const [command, ...rest] = positionals;
  if (values.version || values.help || command === "help") {
    print(values.version ? VERSION : USAGE);
    return 0;
  }
  const lang = oneOf("--lang", values.lang, LANGUAGES) ?? "en";
  switch (command) {
    case "scan":
      return scan(rest, values, lang);
    case "check":
      if (!rest.length) throw new UsageError("check needs a model id, for example: llm-hub check gpt-4.1");
      return answer(checkModel, renderCheck, { model: rest.join(" ") }, values, lang);
    case "decide":
      if (rest.length) throw new UsageError(`decide takes options only; unexpected "${rest[0]}".`);
      return answer(decideModel, renderDecision, selection(values), values, lang);
    case "route":
      if (!rest.length)
        throw new UsageError(
          "route needs the ids of the models you have, for example: llm-hub route gpt-6.2-sol claude-sonnet-5-6"
        );
      return answer(
        routeModels,
        renderRoute,
        {
          ...selection(values),
          models: rest,
          export: oneOf("--export", values.export, Object.keys(exporters.TARGETS)),
          endpoints: endpointsFrom(values, rest),
          health: values.health ? readJson(values.health, "The health report") : undefined,
        },
        values,
        lang
      );
    case "brief": {
      if (!rest.length) throw new UsageError("brief needs the ids of the models you use, for example: llm-hub brief gpt-4.1 claude-sonnet-5-6");
      const context = await loadContext(values);
      const result = reviewModels(context, { models: rest, since: values.since, lang });
      print(values.json ? JSON.stringify(result, null, 2) : renderReview(result, vocabulary(context.catalog, lang)));
      return values["fail-on-attention"] && result.attention ? 1 : 0;
    }
    case "changes":
      return answer(listChanges, renderChanges, { models: rest, since: values.since, limit: 50 }, values, lang);
    case "doctor":
      return doctor(rest, values, lang);
    case "savings":
      return saving(rest, values, lang);
    case "mcp":
      return mcp(values, lang);
    default:
      throw new UsageError(command ? `Unknown command "${command}".` : "No command given.");
  }
}

// `llm-hub scan | head` closes the pipe early; that is not worth a stack trace.
process.stdout.on("error", (error) => {
  if (error.code !== "EPIPE") throw error;
});

try {
  process.exitCode = await main(process.argv.slice(2));
} catch (error) {
  // Exit code 1 is reserved for scan findings, so anything that stops a run exits 2.
  const expected = [UsageError, CatalogError, ToolError, DoctorError, SavingsError].some((kind) => error instanceof kind);
  process.stderr.write(`llm-hub: ${expected ? error.message : error.stack}\n`);
  if (error instanceof UsageError) process.stderr.write("Run `llm-hub --help` for usage.\n");
  process.exitCode = 2;
}
