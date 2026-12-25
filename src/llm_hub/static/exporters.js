/* Turn a routing decision into configuration for gateways and SDKs.
   Mirrors src/llm_hub/catalog/exporters.py; shared test cases keep them equal.
   A route is an ordered list of steps (primary first): {id, provider, query}. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.LLMHubExporters = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Provider slug in this catalog -> the prefix each tool uses. Only long-standing,
  // widely documented prefixes; anything else is flagged for checking.
  const PREFIXES = {
    litellm: { openai: "openai", anthropic: "anthropic", google: "gemini", xai: "xai", deepseek: "deepseek", "mistral-ai": "mistral" },
    slash: { openai: "openai", anthropic: "anthropic", google: "google", deepseek: "deepseek" },
    colon: { openai: "openai", anthropic: "anthropic" },
  };

  const TARGETS = {
    litellm: { title: "LiteLLM proxy (config.yaml)", language: "yaml", doc: "https://docs.litellm.ai/docs/proxy/reliability" },
    openrouter: { title: "OpenRouter (request body)", language: "json", doc: "https://openrouter.ai/docs/guides/routing/model-fallbacks" },
    vercel: { title: "Vercel AI SDK / AI Gateway", language: "ts", doc: "https://vercel.com/docs/ai-gateway/models-and-providers/model-fallbacks" },
    portkey: { title: "Portkey (config JSON)", language: "json", doc: "https://portkey.ai/docs/product/ai-gateway/fallbacks" },
    langchain: { title: "LangChain (Python)", language: "python", doc: "https://docs.langchain.com/oss/python/langchain/middleware/built-in" },
    "pydantic-ai": { title: "Pydantic AI", language: "python", doc: "https://github.com/pydantic/pydantic-ai/blob/main/docs/models/overview.md" },
  };

  const NOTES = {
    check_ids: {
      en: "These ids were built by convention and may differ from the tool's own names: {ids}. Check each before use.",
      zh: "这些 ID 是按惯例拼出来的，可能和该工具里的实际名称不同：{ids}。使用前逐个确认。",
    },
    litellm_keys: {
      en: "Aliases under model_name are yours to rename. Set each API key in the environment variable shown.",
      zh: "model_name 下的别名可以自行改名。按所示的环境变量名设置各家的 API 密钥。",
    },
    litellm_trigger: {
      en: "LiteLLM retries the same model first (num_retries), then walks the fallback list.",
      zh: "LiteLLM 先在同一个模型上重试（num_retries），再按回退列表依次尝试。",
    },
    openrouter_trigger: {
      en: "OpenRouter tries the next model on any error, and bills the model that answered.",
      zh: "OpenRouter 遇到任何错误都会换下一个模型，并按实际作答的模型计费。",
    },
    vercel_trigger: {
      en: "`model` is the primary; `models` holds fallbacks only, tried in order.",
      zh: "`model` 是首选；`models` 只放备用模型，按顺序尝试。",
    },
    portkey_slugs: {
      en: "Replace each @provider with the provider slug you defined in Portkey's Model Catalog. By default any non-2xx response triggers the next target.",
      zh: "把每个 @provider 换成你在 Portkey Model Catalog 里定义的 provider slug。默认任何非 2xx 响应都会触发下一个目标。",
    },
    sdk_trigger: {
      en: "Falls back when a call raises. The provider SDK's own retries run first; consider turning them down.",
      zh: "调用抛出异常时回退。厂商 SDK 自带的重试会先执行，可以考虑调低。",
    },
    team_roles: {
      en: "One alias per role: call the proxy with the role name as the model.",
      zh: "每个角色一个别名：调用代理时把角色名当作模型名。",
    },
  };

  // The id a tool expects for one step, recording ids that are only conventional.
  function ident(step, style, separator, unsure) {
    const query = String(step.query || step.id);
    if (style !== "litellm" && query.includes(separator)) return query;
    const prefix = PREFIXES[style][step.provider];
    const value = `${prefix || step.provider}${separator}${step.id}`;
    if (prefix === undefined || style === "slash") unsure.push(value);
    return value;
  }

  const env = (provider) => provider.replace(/[^\p{L}\p{N}]/gu, "_").toUpperCase() + "_API_KEY";

  function note(code, values) {
    const out = {};
    for (const lang of Object.keys(NOTES[code])) {
      out[lang] = NOTES[code][lang].replace(/\{(\w+)\}/g, (_, key) => (values || {})[key]);
    }
    return out;
  }

  function finish(target, content, notes, unsure) {
    if (unsure.length) notes = notes.concat([note("check_ids", { ids: [...new Set(unsure)].join(", ") })]);
    return { target, ...TARGETS[target], content, notes };
  }

  // Python's json.dumps spacing, so both engines print the same text.
  const pyJson = (value) => JSON.stringify(value).replace(/":/g, '": ').replace(/",/g, '", ').replace(/\],/g, "], ");

  function litellm(routes, team) {
    const unsure = [];
    const entries = [];
    const chains = [];
    for (const [role, steps] of Object.entries(routes)) {
      const aliases = steps.map((step, position) => (team ? (position === 0 ? role : `${role}-fallback-${position}`) : step.id));
      steps.forEach((step, position) => entries.push([aliases[position], step]));
      chains.push([aliases[0], aliases.slice(1)]);
    }
    const lines = ["model_list:"];
    const seen = new Set();
    for (const [alias, step] of entries) {
      if (seen.has(alias)) continue;
      seen.add(alias);
      lines.push(`  - model_name: ${alias}`, "    litellm_params:", `      model: ${ident(step, "litellm", "/", unsure)}`, `      api_key: os.environ/${env(step.provider)}`);
    }
    lines.push("", "router_settings:", "  fallbacks:");
    for (const [primary, rest] of chains) if (rest.length) lines.push(`    - ${pyJson({ [primary]: rest })}`);
    const notes = [note("litellm_keys"), note("litellm_trigger")];
    if (team) notes.unshift(note("team_roles"));
    return finish("litellm", lines.join("\n") + "\n", notes, unsure);
  }

  function openrouter(steps) {
    const unsure = [];
    const body = { models: steps.map((step) => ident(step, "slash", "/", unsure)) };
    return finish("openrouter", JSON.stringify(body, null, 2) + "\n", [note("openrouter_trigger")], unsure);
  }

  function vercel(steps) {
    const unsure = [];
    const ids = steps.map((step) => ident(step, "slash", "/", unsure));
    const fallbacks = ids.slice(1).map((value) => `'${value}'`).join(", ");
    const content =
      "import { generateText } from 'ai';\n\n" +
      "const { text } = await generateText({\n" +
      `  model: '${ids[0]}',\n` +
      "  prompt: '...',\n" +
      "  providerOptions: {\n" +
      `    gateway: { models: [${fallbacks}] },\n` +
      "  },\n" +
      "});\n";
    return finish("vercel", content, [note("vercel_trigger")], unsure);
  }

  function portkey(steps) {
    const body = {
      strategy: { mode: "fallback" },
      targets: steps.map((step) => ({ override_params: { model: `@${step.provider}/${step.id}` } })),
    };
    return finish("portkey", JSON.stringify(body, null, 2) + "\n", [note("portkey_slugs")], []);
  }

  function langchain(steps) {
    const unsure = [];
    const ids = steps.map((step) => ident(step, "colon", ":", unsure));
    const rest = ids.slice(1).map((value) => `    init_chat_model("${value}"),\n`).join("");
    const content =
      "from langchain.chat_models import init_chat_model\n\n" + `primary = init_chat_model("${ids[0]}")\n` + `llm = primary.with_fallbacks([\n${rest}])\n`;
    return finish("langchain", content, [note("sdk_trigger")], unsure);
  }

  function pydanticAi(steps) {
    const unsure = [];
    const ids = steps.map((step) => ident(step, "colon", ":", unsure));
    const args = ids.map((value) => `    '${value}',\n`).join("");
    const content =
      "from pydantic_ai import Agent\n" + "from pydantic_ai.models.fallback import FallbackModel\n\n" + `model = FallbackModel(\n${args})\n` + "agent = Agent(model)\n";
    return finish("pydantic-ai", content, [note("sdk_trigger")], unsure);
  }

  // Configuration for one ordered list of models (primary first).
  function exportRoute(steps, target) {
    if (!TARGETS[target]) throw new Error(`Unknown export target: ${target}`);
    if (!steps.length) throw new Error("Nothing to export: the route has no models.");
    if (target === "litellm") return litellm({ primary: steps }, false);
    return { openrouter, vercel, portkey, langchain, "pydantic-ai": pydanticAi }[target](steps);
  }

  // Configuration for a role -> models map. Only LiteLLM holds a whole team in one file.
  function exportTeam(routes, target) {
    if ((target || "litellm") !== "litellm") throw new Error("Team export supports LiteLLM only; export each role's route otherwise.");
    const kept = Object.fromEntries(Object.entries(routes).filter(([, steps]) => steps.length));
    if (!Object.keys(kept).length) throw new Error("Nothing to export: no role has a model.");
    return litellm(kept, true);
  }

  return { TARGETS, exportRoute, exportTeam };
});
