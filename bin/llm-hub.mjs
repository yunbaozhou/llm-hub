#!/usr/bin/env node
// llm-hub: pick, route and check large language models from the command line.
import { parseArgs } from "node:util";

import { asOf, CatalogError, catalogSource, currentDate, DEFAULT_CATALOG, loadCatalog } from "./catalog.mjs";
import { engine, exporters, VERSION } from "./engine.mjs";
import { vocabulary } from "./localize.mjs";
import { LANGUAGES } from "./messages.mjs";
import { renderCheck, renderDecision, renderRoute } from "./render.mjs";
import { failing, githubAnnotations, scanPaths, summarize, textReport } from "./scan.mjs";
import { checkModel, decideModel, routeModels, ToolError } from "./tools.mjs";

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

Exit codes: 0 fine, 1 scan found what --fail-on or --fail-within-days names, 2 the command could not run.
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
        },
        values,
        lang
      );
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
  const expected = error instanceof UsageError || error instanceof CatalogError || error instanceof ToolError;
  process.stderr.write(`llm-hub: ${expected ? error.message : error.stack}\n`);
  if (error instanceof UsageError) process.stderr.write("Run `llm-hub --help` for usage.\n");
  process.exitCode = 2;
}
