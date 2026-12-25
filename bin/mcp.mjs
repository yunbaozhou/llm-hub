// MCP server over stdio. This is the only module that needs the MCP SDK, and
// llm-hub.mjs imports it only for the `mcp` command.
import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import { z } from "zod";

import { CatalogError } from "./catalog.mjs";
import { engine, exporters, VERSION } from "./engine.mjs";
import { LANGUAGES } from "./messages.mjs";
import * as tools from "./tools.mjs";

const READ_ONLY = { readOnlyHint: true, idempotentHint: true, openWorldHint: false };
const REFRESH_MS = 60 * 60 * 1000;

const INSTRUCTIONS = `LLM Hub decides which large language model to use, with evidence.

- decide_model: one model for a task, chosen from the whole catalog, with fallbacks.
- route_models: you already have a fixed set of models; get which to call first and the
  order to fall back in. Never picks outside your list.
- plan_agent_team: a model per role of a multi-agent system (pass \`models\` to use only
  the ones you have).
- check_model: before calling a model id you were given, is it still valid?
- list_lifecycle: every deprecated and retired model, to audit a list of ids.
- estimate_cost: what a workload costs on each model.
- get_model, search_models, list_strengths: look up and browse.

Every strength carries a basis: "benchmark" (top third of current models on an independent
measurement), "provider_declared" (the vendor's own documentation) or "rule_derived"
(follows from verified specs). Every decision returns the rule and reasons that produced it;
nothing here is a score of LLM Hub's own.`;

// Optional parameters also accept null, which some clients send for "not set".
const text = (description) => z.string().nullish().describe(description);
const list = (description) => z.array(z.string()).nullish().describe(description);
const count = (description, minimum = 0) => z.number().int().min(minimum).nullish().describe(description);
const flag = (description) => z.boolean().nullish().describe(description);

/** Parameters that several tools share. */
function shared(defaultLang) {
  return {
    lang: z.enum(LANGUAGES).nullish().default(defaultLang).describe("Language of labels, explanations and summaries."),
    task: text(
      "Plain description of the job, in English or Chinese. Keywords in it are mapped to strength ids; see interpreted_from_task in the result."
    ),
    max_monthly_usd: z
      .number()
      .positive()
      .nullish()
      .describe("Hard requirement: monthly cost of the workload must not exceed this many US dollars."),
    strengths: list("Strength ids the work needs, e.g. ['coding', 'agentic']. Ids come from list_strengths."),
    priority: z
      .enum(engine.PRIORITIES)
      .nullish()
      .describe(
        "quality: strongest evidence. balanced (default): cheapest among the strongest. budget: cheapest that meets every requirement."
      ),
    provider: text("Provider slug, e.g. 'openai'."),
    min_context: count("Hard requirement: minimum context window in tokens.", 1),
    open_weights: flag("True to keep only models with published weights, false for API-only models."),
    input_tokens: count("Input tokens per request, to price your workload instead of the reference one."),
    output_tokens: count("Output tokens per request."),
    requests_per_month: count("Requests per month.", 1),
    model: z.string().describe("Any model id, alias or name, e.g. 'gpt-4.1' or 'anthropic/claude-sonnet-5-6'."),
  };
}

function definitions(defaultLang) {
  const p = shared(defaultLang);
  return [
    {
      name: "decide_model",
      title: "Decide: one model for a task",
      description:
        "Use when you need ONE model for a job and may choose from the whole catalog. Returns the pick with its evidence " +
        "and sources, the rule and reasons that chose it, a cheaper and a stronger alternative when they exist, and " +
        "fallbacks from other providers. If your set of models is already fixed, use route_models instead.",
      shape: {
        task: p.task,
        strengths: p.strengths,
        priority: p.priority,
        provider: p.provider,
        min_context: p.min_context,
        open_weights: p.open_weights,
        max_monthly_usd: p.max_monthly_usd,
        input_tokens: p.input_tokens,
        output_tokens: p.output_tokens,
        requests_per_month: p.requests_per_month,
        lang: p.lang,
      },
      run: tools.decideModel,
    },
    {
      name: "route_models",
      title: "Order your own models: primary and fallbacks",
      description:
        "Use when the set of models is already fixed (the keys you hold, what your gateway exposes, what your " +
        "organisation approved) and you need to know which to call first and which to fall back to. Returns `primary`, " +
        "ordered `fallbacks` with the reason for each position, `excluded` (unknown ids, retired models, models failing " +
        "a hard requirement), warnings such as a single-provider chain, and a `routing` block that echoes your own ids. " +
        "It never picks a model outside the list; use decide_model to choose from the whole catalog.",
      shape: {
        models: z
          .array(z.string())
          .min(1)
          .max(50)
          .describe(
            "Ids of the models you can call, in any spelling: API id, gateway id such as 'anthropic/claude-sonnet-5-6', or name."
          ),
        task: p.task,
        strengths: p.strengths,
        priority: p.priority,
        min_context: p.min_context,
        needs_image_input: flag("Hard requirement: must accept images."),
        max_monthly_usd: p.max_monthly_usd,
        input_tokens: p.input_tokens,
        output_tokens: p.output_tokens,
        requests_per_month: p.requests_per_month,
        diversify: flag("Make each fallback step change provider while another provider is left (default true)."),
        export: z
          .enum(Object.keys(exporters.TARGETS))
          .nullish()
          .describe(
            "Also return this order as ready-to-paste configuration for a gateway or SDK, with notes on ids to verify."
          ),
        lang: p.lang,
      },
      run: tools.routeModels,
    },
    {
      name: "plan_agent_team",
      title: "Assign models to agent roles",
      description:
        "Use when staffing a multi-agent system: picks a model per role (planner, coder, researcher, reviewer, ...) so " +
        "expensive models go only where the role needs them. Returns each decision with its rule and a `routing` table " +
        "of role -> model with fallbacks from other providers. Pass `models` to staff the team only from the models you have.",
      shape: {
        roles: list("Role ids; all roles when omitted. Ids come from list_strengths."),
        priority: p.priority.describe("Override every role's own default priority: quality, balanced or budget."),
        provider: text("Keep the whole team on one provider (slug)."),
        open_weights: p.open_weights,
        models: list("Only choose among these model ids: the ones you can call."),
        lang: p.lang,
      },
      run: tools.planAgentTeam,
    },
    {
      name: "estimate_cost",
      title: "Price a workload",
      description:
        "Use to compare what a workload costs per month across current models, cheapest first, with the price tier that " +
        "applies to the request size and date, and `warnings` when the workload sits on or near a price step. Costs in " +
        "other currencies are also given in USD at a fixed reference rate. " +
        "Pass `models` to price only those.",
      shape: {
        input_tokens: z.number().int().min(0).describe("Input tokens per request."),
        output_tokens: z.number().int().min(0).describe("Output tokens per request."),
        requests_per_month: count("Requests per month (default 1000).", 1),
        cached_fraction: z
          .number()
          .min(0)
          .max(1)
          .nullish()
          .describe("Share of input tokens read from cache, 0 to 1 (default 0)."),
        models: list("Only these model ids; every priced current model when omitted."),
        strengths: list("Keep only models with evidence for these strength ids."),
        limit: z.number().int().min(1).max(100).nullish().describe("Rows to return (default 15)."),
        lang: p.lang,
      },
      run: tools.estimateCost,
    },
    {
      name: "check_model",
      title: "Check a model id",
      description:
        "Use before calling a model id you were given or found in code or configuration: is it current, deprecated or " +
        "retired, when does it retire, which replacement does the provider name, what should be used instead, and what " +
        "the move changes (`migration`: price, monthly cost, limits, inputs and features lost or gained).",
      shape: { model: p.model, lang: p.lang },
      run: tools.checkModel,
    },
    {
      name: "list_lifecycle",
      title: "List deprecations and retirements",
      description:
        "Use to audit a list of model ids or plan migrations: every deprecated and retired model with its dates and the " +
        "provider's named replacement, upcoming retirements first.",
      shape: { lang: p.lang },
      run: tools.listLifecycle,
    },
    {
      name: "get_model",
      title: "Get a model profile",
      description:
        "Use to read one model's full record: strengths with basis and evidence links, benchmark results, API ids per " +
        "channel, context and output limits, modalities, features, price tiers and lifecycle dates.",
      shape: { model: p.model, lang: p.lang },
      run: tools.getModel,
    },
    {
      name: "search_models",
      title: "Search models",
      description:
        "Use to find models when you do not know the exact id: by part of a name or API id, by provider or by strength. " +
        "Returns compact cards, most recently released or verified first.",
      shape: {
        query: text("Part of a model name or API model id."),
        provider: p.provider,
        strength: text("Keep models with evidence for this strength id."),
        include_stale: flag("Also list retired models and records not verified in the last year (default true)."),
        limit: z.number().int().min(1).max(50).nullish().describe("Cards to return (default 10)."),
        lang: p.lang,
      },
      run: tools.searchModels,
    },
    {
      name: "list_strengths",
      title: "List strengths, priorities and roles",
      description:
        "Call this first if you are unsure which ids the other tools accept: lists the strength ids with how many models " +
        "evidence each, the evidence bases, the priorities and their rules, the agent roles and the benchmarks used.",
      shape: { lang: p.lang },
      run: tools.listStrengths,
    },
  ];
}

/** Keep one loaded catalog, reloading it now and then so a long-lived server follows the daily updates. */
export function refreshing(load, { every = REFRESH_MS, now = Date.now } = {}) {
  let current = null;
  let loadedAt = 0;
  let pending = null;
  return async () => {
    if (current && now() - loadedAt < every) return current;
    pending ??= load()
      .then(
        (context) => {
          current = context;
        },
        (error) => {
          // A failed refresh keeps the copy in memory; only a first load has nothing to fall back on.
          if (!current) throw error;
        }
      )
      .finally(() => {
        loadedAt = now();
        pending = null;
      });
    await pending;
    return current;
  };
}

function buildServer(context, { lang = "en" } = {}) {
  const server = new McpServer({ name: "LLM Hub", version: VERSION }, { instructions: INSTRUCTIONS });
  for (const { name, title, description, shape, run } of definitions(lang)) {
    server.registerTool(
      name,
      { title, description, inputSchema: z.object(shape), annotations: READ_ONLY },
      async (given) => {
        try {
          const result = run(await context(), { ...given, lang: given.lang ?? lang });
          return { content: [{ type: "text", text: JSON.stringify(result) }] };
        } catch (error) {
          if (!(error instanceof tools.ToolError) && !(error instanceof CatalogError)) console.error(error);
          return { content: [{ type: "text", text: JSON.stringify({ error: error.message }) }], isError: true };
        }
      }
    );
  }
  return server;
}

/** Serve over stdio until the client closes its end. `load` returns { catalog, site }. */
export function serve(load, options = {}) {
  const context = refreshing(load);
  // Warm the catalog so the first call is fast; a failure is reported by the tool that needs it.
  context().catch((error) => console.error(`llm-hub: ${error.message}`));
  return serveStdio(() => buildServer(context, options), {
    onerror: (error) => console.error(`llm-hub: ${error.message}`),
  });
}
