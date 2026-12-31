// llm-hub doctor: test the models you can call, from your machine, with your own keys.
//
// Nothing here goes through LLM Hub: each request is sent straight to the endpoint you
// name, with the key read from the environment variable you name. Keys are never printed
// or written to the report. Nothing is sent until the caller passes `run: true`; before
// that the function returns a plan with the number of requests and an estimated cost.
import fs from "node:fs";

import { engine } from "./engine.mjs";

export class DoctorError extends Error {}

const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]"]);
const TIMEOUT_MS = 45_000;
const CONCURRENCY = 3;
/** Tokens a probe is assumed to use, for the estimate shown before anything is sent. */
export const PROBES = {
  ping: { input_tokens: 30, output_tokens: 64 },
  tools: { input_tokens: 110, output_tokens: 64 },
  vision: { input_tokens: 300, output_tokens: 32 },
};
const ONE_PIXEL =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
const TIME_TOOL = {
  type: "function",
  function: {
    name: "get_time",
    description: "Returns the current time.",
    parameters: { type: "object", properties: {}, required: [] },
  },
};

/**
 * Endpoints from a file or from flags.
 *
 * File: {"endpoints": [{"name", "base_url", "api_key_env", "models": [...]}]}.
 * Flags: one endpoint from --base-url, --key-env and the model ids on the command line.
 */
export function readEndpoints({ file, baseUrl, keyEnv, name, models = [] }, read = (path) => fs.readFileSync(path, "utf8")) {
  let endpoints;
  if (file) {
    let document;
    try {
      document = JSON.parse(read(file));
    } catch (error) {
      throw new DoctorError(`${file} could not be read as JSON: ${error.message}`);
    }
    endpoints = Array.isArray(document) ? document : document.endpoints;
    if (!Array.isArray(endpoints)) throw new DoctorError(`${file} needs an "endpoints" list.`);
  } else {
    if (!baseUrl) throw new DoctorError("Name the endpoint with --base-url, or give a file that lists your endpoints.");
    endpoints = [{ name: name || null, base_url: baseUrl, api_key_env: keyEnv || null, models }];
  }
  return endpoints.map((item, place) => {
    if (!item || typeof item.base_url !== "string") throw new DoctorError(`Endpoint ${place + 1} needs a base_url.`);
    const ids = [...new Set((item.models || []).map((id) => String(id).trim()).filter(Boolean))];
    if (!ids.length) throw new DoctorError(`Endpoint ${item.name || item.base_url} lists no models.`);
    let url;
    try {
      url = new URL(item.base_url);
    } catch {
      throw new DoctorError(`${item.base_url} is not an address.`);
    }
    return {
      name: String(item.name || url.host),
      base_url: item.base_url.replace(/\/+$/, ""),
      origin: url.origin,
      api_key_env: item.api_key_env || null,
      models: ids,
    };
  });
}

function checkAddress(endpoint, allowHttp) {
  const url = new URL(endpoint.base_url);
  if (url.protocol === "https:") return;
  if (url.protocol === "http:" && (LOOPBACK.has(url.hostname) || allowHttp)) return;
  throw new DoctorError(
    `${endpoint.base_url} is not https. A key sent over plain http can be read on the way; pass --allow-http if this address is on your own network.`
  );
}

/** What a run would send and roughly cost, without sending anything. */
export function plan(catalog, endpoints, options = {}) {
  const kinds = ["ping", ...(options.tools === false ? [] : ["tools"]), ...(options.vision ? ["vision"] : [])];
  let known = 0;
  let unpriced = 0;
  const rows = [];
  for (const endpoint of endpoints) {
    checkAddress(endpoint, options.allowHttp);
    for (const id of endpoint.models) {
      const model = engine.resolve(catalog.models, id);
      let usd = null;
      if (model) {
        usd = 0;
        for (const kind of kinds) {
          const cost = engine.estimateCost(model, { ...PROBES[kind], requests: 1, cached_fraction: 0 }, catalog.today);
          usd = cost && usd != null ? usd + cost.monthly_usd : null;
        }
      }
      if (usd == null) unpriced += 1;
      else known += usd;
      rows.push({ id, endpoint: endpoint.name, known: Boolean(model), estimated_usd: usd });
    }
  }
  return {
    probes: kinds,
    models: rows.length,
    requests: rows.length * kinds.length,
    estimated_usd: Number(known.toFixed(6)),
    unpriced_models: unpriced,
    rows,
    endpoints: endpoints.map((item) => ({ name: item.name, address: item.origin, key_from: item.api_key_env, models: item.models.length })),
  };
}

async function post(endpoint, key, body, fetchImpl) {
  const started = performance.now();
  const response = await fetchImpl(`${endpoint.base_url}/chat/completions`, {
    method: "POST",
    redirect: "manual",
    headers: { "content-type": "application/json", ...(key ? { authorization: `Bearer ${key}` } : {}) },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return { response, started };
}

async function failure(response) {
  let detail = "";
  try {
    const text = await response.text();
    const parsed = JSON.parse(text);
    detail = parsed?.error?.message || parsed?.message || "";
  } catch {
    detail = "";
  }
  return { status: response.status, detail: String(detail).slice(0, 160) };
}

/** A small request body; a model that refuses `max_tokens` gets `max_completion_tokens`. */
async function send(endpoint, key, body, limit, fetchImpl) {
  let { response, started } = await post(endpoint, key, { ...body, max_tokens: limit }, fetchImpl);
  if (response.status === 400) {
    const { detail } = await failure(response.clone());
    if (/max_completion_tokens|max_tokens/i.test(detail)) {
      ({ response, started } = await post(endpoint, key, { ...body, max_completion_tokens: limit }, fetchImpl));
    }
  }
  return { response, started };
}

async function ping(endpoint, key, id, fetchImpl) {
  const body = { model: id, stream: true, messages: [{ role: "user", content: "Reply with the single word: ok" }] };
  const { response, started } = await send(endpoint, key, body, PROBES.ping.output_tokens, fetchImpl);
  if (!response.ok) {
    const { status, detail } = await failure(response);
    return { ok: false, status, error: `HTTP ${status}${detail ? `: ${detail}` : ""}` };
  }
  let first = null;
  let characters = 0;
  let buffer = "";
  const decoder = new TextDecoder();
  for await (const chunk of response.body) {
    buffer += decoder.decode(chunk, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (!data || data === "[DONE]") continue;
      let delta;
      try {
        delta = JSON.parse(data).choices?.[0]?.delta;
      } catch {
        continue;
      }
      const text = (delta?.content || "") + (delta?.reasoning_content || delta?.reasoning || "");
      if (text && first == null) first = performance.now() - started;
      characters += text.length;
    }
  }
  const total = performance.now() - started;
  const writing = first == null ? 0 : (total - first) / 1000;
  return {
    ok: true,
    status: response.status,
    first_token_ms: first == null ? null : Math.round(first),
    total_ms: Math.round(total),
    // About four characters to a token; too little text to measure gives no rate.
    tokens_per_second: writing > 0.05 && characters >= 40 ? Math.round(characters / 4 / writing) : null,
  };
}

async function ask(endpoint, key, body, limit, fetchImpl) {
  const { response } = await send(endpoint, key, { ...body, stream: false }, limit, fetchImpl);
  if (!response.ok) {
    const { status, detail } = await failure(response);
    return { error: `HTTP ${status}${detail ? `: ${detail}` : ""}` };
  }
  return { message: (await response.json()).choices?.[0]?.message || {} };
}

async function probe(endpoint, key, id, options, fetchImpl) {
  const result = { id, endpoint: endpoint.name };
  try {
    Object.assign(result, await ping(endpoint, key, id, fetchImpl));
  } catch (error) {
    return { ...result, ok: false, error: error.name === "TimeoutError" ? "no answer within 45 seconds" : String(error.cause?.code || error.message).slice(0, 160) };
  }
  if (!result.ok) return result;
  const extra = async (kind, body, limit, read) => {
    try {
      const answer = await ask(endpoint, key, body, limit, fetchImpl);
      result[kind] = answer.error ? false : read(answer.message);
      if (answer.error) result[`${kind}_error`] = answer.error;
    } catch (error) {
      result[kind] = null;
      result[`${kind}_error`] = String(error.cause?.code || error.message).slice(0, 160);
    }
  };
  if (options.tools !== false) {
    const body = { model: id, tools: [TIME_TOOL], tool_choice: "auto", messages: [{ role: "user", content: "What time is it? Call the get_time tool." }] };
    await extra("tools", body, PROBES.tools.output_tokens, (message) => Array.isArray(message.tool_calls) && message.tool_calls.length > 0);
  }
  if (options.vision) {
    const content = [{ type: "text", text: "What colour is this image? One word." }, { type: "image_url", image_url: { url: ONE_PIXEL } }];
    await extra("vision", { model: id, messages: [{ role: "user", content }] }, PROBES.vision.output_tokens, () => true);
  }
  return result;
}

/**
 * Test every model. Returns a report: one result per model, what the catalog says about
 * each id, and which models share one address.
 */
export async function examine(catalog, endpoints, options = {}) {
  const { env = process.env, fetchImpl = fetch, maxUsd = 0.1 } = options;
  const outline = plan(catalog, endpoints, options);
  if (outline.estimated_usd > maxUsd) {
    throw new DoctorError(
      `The estimate is $${outline.estimated_usd.toFixed(4)}, over the limit of $${maxUsd}. Raise it with --max-usd or test fewer models.`
    );
  }
  const jobs = [];
  for (const endpoint of endpoints) {
    const key = endpoint.api_key_env ? env[endpoint.api_key_env] : null;
    if (endpoint.api_key_env && !key) {
      throw new DoctorError(`${endpoint.name}: the environment variable ${endpoint.api_key_env} is not set.`);
    }
    for (const id of endpoint.models) jobs.push(() => probe(endpoint, key, id, options, fetchImpl));
  }
  const results = new Array(jobs.length);
  let next = 0;
  const worker = async () => {
    while (next < jobs.length) {
      const mine = next++;
      results[mine] = await jobs[mine]();
    }
  };
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, jobs.length) }, worker));

  for (const result of results) {
    const known = engine.check(catalog.models, result.id, catalog.today);
    result.catalog = known.found
      ? { found: true, name: known.model.name, slug: known.model.slug, verdict: known.verdict, retires: known.retires ?? null }
      : { found: false, verdict: "unknown" };
  }
  // Models behind one address fail together when that address fails.
  const byOrigin = new Map();
  for (const endpoint of endpoints) byOrigin.set(endpoint.origin, [...(byOrigin.get(endpoint.origin) || []), ...endpoint.models]);
  const warnings = [];
  if (results.length > 1 && byOrigin.size === 1) warnings.push({ code: "single_endpoint", address: [...byOrigin.keys()][0], models: results.length });
  const down = results.filter((item) => !item.ok);
  if (down.length) warnings.push({ code: "unreachable", models: down.map((item) => item.id) });
  const leaving = results.filter((item) => ["deprecated", "retired"].includes(item.catalog.verdict));
  if (leaving.length) warnings.push({ code: "leaving", models: leaving.map((item) => item.id) });
  return {
    generated_at: new Date().toISOString(),
    catalog_as_of: catalog.today,
    probes: outline.probes,
    requests: outline.requests,
    estimated_usd: outline.estimated_usd,
    endpoints: outline.endpoints,
    results,
    warnings,
  };
}

const TEXT = {
  en: {
    planHead: (outline) =>
      `Would send ${outline.requests} request${outline.requests === 1 ? "" : "s"} (${outline.probes.join(", ")}) to ${outline.models} model${outline.models === 1 ? "" : "s"}, straight from this machine to your endpoints.`,
    planCost: (outline) =>
      `Estimated cost at list price: about $${outline.estimated_usd.toFixed(4)}${outline.unpriced_models ? `, plus ${outline.unpriced_models} model(s) with no price on record` : ""}.`,
    planEndpoint: (item) => `  ${item.name}: ${item.address}, ${item.models} model(s), key from ${item.key_from ? `$${item.key_from}` : "none"}`,
    planRun: "Nothing was sent. Add --run to send these requests.",
    ok: "ok",
    down: "DOWN",
    firstToken: (ms) => `${ms} ms to first token`,
    rate: (value) => `${value} tok/s`,
    tools: (value) => (value === true ? "tools ok" : value === false ? "no tool call" : "tools untested"),
    vision: (value) => (value === true ? "image ok" : "image refused"),
    unknown: "not in the catalog",
    verdict: { current: "current", deprecated: "deprecated", retired: "retired", legacy: "legacy", unverified: "unverified", announced: "announced" },
    retires: (date) => `, retires ${date}`,
    warnings: {
      single_endpoint: (item) => `All ${item.models} models go through ${item.address}: when it fails, they fail together. A fallback needs a second endpoint.`,
      unreachable: (item) => `Did not answer: ${item.models.join(", ")}. Leave them out of your routing until they do.`,
      leaving: (item) => `Deprecated or retired according to the catalog: ${item.models.join(", ")}. Run \`llm-hub check <id>\` for the replacement.`,
    },
    next: (file) => `Order them with these results: llm-hub route --health ${file} --strength <id>`,
  },
  zh: {
    planHead: (outline) => `将从这台机器直接向你的接口地址发送 ${outline.requests} 个请求（${outline.probes.join("、")}），测试 ${outline.models} 个模型。`,
    planCost: (outline) =>
      `按公开价格估算约 $${outline.estimated_usd.toFixed(4)}${outline.unpriced_models ? `，另有 ${outline.unpriced_models} 个模型没有价格记录` : ""}。`,
    planEndpoint: (item) => `  ${item.name}：${item.address}，${item.models} 个模型，密钥取自 ${item.key_from ? `$${item.key_from}` : "无"}`,
    planRun: "还没有发送任何请求。加上 --run 才会发送。",
    ok: "正常",
    down: "不通",
    firstToken: (ms) => `首字 ${ms} 毫秒`,
    rate: (value) => `${value} tok/s`,
    tools: (value) => (value === true ? "工具调用正常" : value === false ? "没有发起工具调用" : "工具调用未测"),
    vision: (value) => (value === true ? "图片可用" : "图片被拒"),
    unknown: "目录里没有",
    verdict: { current: "在售", deprecated: "已废弃", retired: "已下线", legacy: "旧版", unverified: "待复核", announced: "已公布" },
    retires: (date) => `，${date} 下线`,
    warnings: {
      single_endpoint: (item) => `全部 ${item.models} 个模型都走 ${item.address}：它出问题时会一起失效。要有真正的备用，需要第二个接口地址。`,
      unreachable: (item) => `没有应答：${item.models.join("、")}。恢复之前不要把它们排进路由。`,
      leaving: (item) => `目录显示已废弃或已下线：${item.models.join("、")}。用 \`llm-hub check <id>\` 查替代型号。`,
    },
    next: (file) => `用这份结果排主备：llm-hub route --health ${file} --strength <id>`,
  },
};

export function renderPlan(outline, lang = "en") {
  const say = TEXT[lang] || TEXT.en;
  return [say.planHead(outline), ...outline.endpoints.map(say.planEndpoint), say.planCost(outline), say.planRun].join("\n");
}

export function renderReport(report, lang = "en", saved = null) {
  const say = TEXT[lang] || TEXT.en;
  const lines = report.results.map((item) => {
    const known = item.catalog.found
      ? `${item.catalog.name} (${say.verdict[item.catalog.verdict] || item.catalog.verdict}${item.catalog.retires ? say.retires(item.catalog.retires) : ""})`
      : say.unknown;
    if (!item.ok) return `${say.down}  ${item.id} @${item.endpoint} → ${known}\n      ${item.error}`;
    const facts = [
      item.first_token_ms != null ? say.firstToken(item.first_token_ms) : null,
      item.tokens_per_second != null ? say.rate(item.tokens_per_second) : null,
      "tools" in item ? say.tools(item.tools) : null,
      "vision" in item ? say.vision(item.vision) : null,
    ].filter(Boolean);
    return `${say.ok}  ${item.id} @${item.endpoint} → ${known}\n      ${facts.join(", ")}`;
  });
  for (const warning of report.warnings) lines.push(`! ${say.warnings[warning.code](warning)}`);
  if (saved) lines.push(say.next(saved));
  return lines.join("\n");
}
