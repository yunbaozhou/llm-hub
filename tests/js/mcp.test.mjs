// A round trip through the MCP server as an agent would make it: the server runs as
// a child process and the SDK client talks to it over stdio.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { after, before, test } from "node:test";

import {
  Client,
  CLIENT_CAPABILITIES_META_KEY,
  CLIENT_INFO_META_KEY,
  PROTOCOL_VERSION_META_KEY,
} from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";

import { refreshing } from "../../bin/mcp.mjs";
import { BIN, sampleIds, suppliedCatalog } from "./helpers.mjs";

const TOOLS = [
  "check_model",
  "decide_model",
  "estimate_cost",
  "estimate_savings",
  "get_model",
  "list_changes",
  "list_lifecycle",
  "list_strengths",
  "plan_agent_team",
  "review_models",
  "route_models",
  "search_models",
];
const { file, catalog, env } = suppliedCatalog();
const ids = sampleIds(catalog);
const serverEnv = { ...process.env, ...env };
const client = new Client({ name: "llm-hub-tests", version: "0" });

async function call(name, args) {
  const result = await client.callTool({ name, arguments: args });
  assert.equal(result.content.length, 1);
  assert.equal(result.content[0].type, "text");
  return { ...result, data: JSON.parse(result.content[0].text) };
}

before(async () => {
  await client.connect(
    new StdioClientTransport({
      command: process.execPath,
      args: [BIN, "mcp", "--catalog", file],
      env: serverEnv,
      stderr: "pipe",
    })
  );
});
after(() => client.close());

test("the server introduces itself and says when to use which tool", () => {
  assert.equal(client.getServerVersion().name, "LLM Hub");
  assert.match(client.getServerVersion().version, /^\d+\.\d+\.\d+$/);
  const instructions = client.getInstructions();
  for (const name of ["decide_model", "route_models", "plan_agent_team", "check_model", "estimate_cost"]) {
    assert.ok(instructions.includes(name), name);
  }
});

test("it lists the twelve read-only tools, each described and with a lang parameter", async () => {
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map((tool) => tool.name).sort(), TOOLS);
  for (const tool of tools) {
    assert.equal(tool.annotations.readOnlyHint, true, tool.name);
    assert.ok(tool.title && tool.description.length > 60, tool.name);
    assert.equal(tool.inputSchema.properties.lang.default, "en", tool.name);
    for (const [name, schema] of Object.entries(tool.inputSchema.properties)) {
      assert.ok(schema.description, `${tool.name}.${name} has no description`);
    }
  }
  const byName = Object.fromEntries(tools.map((tool) => [tool.name, tool.inputSchema]));
  assert.deepEqual(byName.route_models.required, ["models"]);
  assert.deepEqual(byName.check_model.required, ["model"]);
  assert.deepEqual(byName.estimate_cost.required, ["input_tokens", "output_tokens"]);
  assert.equal(byName.decide_model.required, undefined);
  for (const name of [
    "task",
    "strengths",
    "priority",
    "provider",
    "min_context",
    "open_weights",
    "input_tokens",
    "output_tokens",
    "requests_per_month",
  ]) {
    assert.ok(byName.decide_model.properties[name], name);
  }
  for (const name of ["task", "strengths", "priority", "min_context", "needs_image_input", "diversify"]) {
    assert.ok(byName.route_models.properties[name], name);
  }
});

test("route_models orders the caller's models and explains itself in the language asked for", async (t) => {
  if (!ids.other) return t.skip("this catalog has models in service from one provider only");
  const given = [`gateway/${ids.first}`, ids.other, "made-up-model-xyz"];
  const { data, isError } = await call("route_models", { models: given, priority: "quality", lang: "zh" });
  assert.ok(!isError);
  assert.deepEqual([data.routing.primary, ...data.routing.fallbacks].sort(), given.slice(0, 2).sort());
  assert.equal(data.rule, catalog.priorities.find((item) => item.id === "quality").rule.zh);
  assert.ok(data.explanation.length && data.explanation.every((line) => typeof line === "string"));
  assert.deepEqual(
    data.excluded.map((item) => [item.query, item.reason, item.message]),
    [["made-up-model-xyz", "unknown", catalog.texts.route.excluded.unknown.zh]]
  );
  for (const claim of data.primary.matched) assert.equal(typeof claim.summary, "string");
});

test("check_model reports the verdict in the catalog's words", async () => {
  const unknown = await call("check_model", { model: "made-up-model-xyz" });
  assert.deepEqual(unknown.data, {
    query: "made-up-model-xyz",
    found: false,
    verdict: "unknown",
    message: catalog.texts.verdicts.unknown.en,
  });
  const leaving = ids.deprecated ?? ids.retired;
  if (leaving) {
    const { data } = await call("check_model", { model: leaving, lang: "zh" });
    assert.equal(data.verdict, ids.deprecated ? "deprecated" : "retired");
    assert.equal(data.message, catalog.texts.verdicts[data.verdict].zh);
    assert.equal(data.replaced_by, catalog.models.find((item) => item.id === leaving).replaced_by);
    assert.notEqual(data.alternatives.pick.id, leaving);
  }
});

test("optional parameters may be sent as null", async () => {
  const { data, isError } = await call("decide_model", {
    task: null,
    strengths: null,
    priority: null,
    provider: null,
    min_context: null,
    open_weights: null,
    input_tokens: null,
    output_tokens: null,
    requests_per_month: null,
    lang: null,
  });
  assert.ok(!isError);
  assert.equal(data.priority, "balanced");
  assert.equal(data.rule, catalog.priorities.find((item) => item.id === "balanced").rule.en);
  assert.ok(data.pick.id);
});

test("a free-text task is accepted whether or not the catalog can interpret it", async () => {
  const { data, isError } = await call("decide_model", { task: "refactor a large codebase" });
  assert.ok(!isError);
  assert.ok(Array.isArray(data.interpreted_from_task));
  for (const id of data.interpreted_from_task) assert.ok(data.wanted.includes(id));
  assert.equal(Boolean(data.note), data.interpreted_from_task.length === 0);
});

test("mistakes come back as tool errors the agent can read", async () => {
  const strength = await call("decide_model", { strengths: ["telepathy"] });
  assert.equal(strength.isError, true);
  assert.match(strength.data.error, /telepathy/);
  const missing = await call("get_model", { model: "made-up-model-xyz" });
  assert.equal(missing.isError, true);
  assert.match(missing.data.error, /made-up-model-xyz/);

  const invalid = await client.callTool({ name: "route_models", arguments: { models: [] } });
  assert.equal(invalid.isError, true);
  const badLang = await client.callTool({ name: "check_model", arguments: { model: ids.first, lang: "fr" } });
  assert.equal(badLang.isError, true);
});

test("every tool answers with compact JSON", async () => {
  const calls = {
    decide_model: {},
    route_models: { models: [ids.first] },
    plan_agent_team: {},
    estimate_cost: { input_tokens: 2000, output_tokens: 500 },
    check_model: { model: ids.first },
    list_lifecycle: {},
    get_model: { model: ids.first },
    search_models: { query: ids.first.slice(0, 3) },
    list_strengths: {},
    review_models: { models: [ids.first, "not-a-model"] },
    list_changes: {},
    estimate_savings: { usage: [{ model: ids.first, input_tokens: 1000000, output_tokens: 200000, requests: 100 }] },
  };
  assert.deepEqual(Object.keys(calls).sort(), TOOLS);
  for (const [name, args] of Object.entries(calls)) {
    const result = await call(name, args);
    assert.ok(!result.isError, name);
    const text = result.content[0].text;
    assert.ok(!text.includes("\n"), `${name} is pretty-printed`);
    assert.ok(text.length < 24_000, `${name} returned ${text.length} characters`);
  }
  const team = (await call("plan_agent_team", {})).data;
  assert.deepEqual(
    team.roles.map((item) => item.role),
    catalog.roles.map((role) => role.id)
  );
  const profile = (await call("get_model", { model: ids.first, lang: "zh" })).data;
  const source = catalog.models.find((item) => item.id === ids.first);
  assert.equal(profile.summary, source.summary.zh ?? source.summary.en);
});

test("--lang sets the language used when a call names none", async () => {
  const chinese = new Client({ name: "llm-hub-tests", version: "0" });
  await chinese.connect(
    new StdioClientTransport({
      command: process.execPath,
      args: [BIN, "mcp", "--catalog", file, "--lang", "zh"],
      env: serverEnv,
      stderr: "pipe",
    })
  );
  try {
    const result = await chinese.callTool({ name: "check_model", arguments: { model: "made-up-model-xyz" } });
    assert.equal(JSON.parse(result.content[0].text).message, catalog.texts.verdicts.unknown.zh);
    const english = await chinese.callTool({
      name: "check_model",
      arguments: { model: "made-up-model-xyz", lang: "en" },
    });
    assert.equal(JSON.parse(english.content[0].text).message, catalog.texts.verdicts.unknown.en);
  } finally {
    await chinese.close();
  }
});

/** Talk to a fresh server in raw JSON-RPC lines, as a client without the SDK would. */
async function rawSession(talk) {
  const server = spawn(process.execPath, [BIN, "mcp", "--catalog", file], {
    env: serverEnv,
    stdio: ["pipe", "pipe", "inherit"],
  });
  const lines = createInterface({ input: server.stdout })[Symbol.asyncIterator]();
  const send = (message) => server.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", ...message })}\n`);
  const receive = async () => JSON.parse((await lines.next()).value);
  try {
    await talk(send, receive);
  } finally {
    server.stdin.end();
    await once(server, "exit");
  }
  assert.equal(server.exitCode, 0, "the server exits when its input closes");
}

test("a client that opens with the 2025 initialize handshake is served", async () => {
  await rawSession(async (send, receive) => {
    send({
      id: 1,
      method: "initialize",
      params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "raw", version: "0" } },
    });
    const hello = await receive();
    assert.equal(hello.result.protocolVersion, "2025-06-18");
    assert.equal(hello.result.serverInfo.name, "LLM Hub");
    send({ method: "notifications/initialized" });
    send({ id: 2, method: "tools/list" });
    assert.deepEqual((await receive()).result.tools.map((tool) => tool.name).sort(), TOOLS);
    send({ id: 3, method: "tools/call", params: { name: "check_model", arguments: { model: "made-up-model-xyz" } } });
    assert.equal(JSON.parse((await receive()).result.content[0].text).verdict, "unknown");
  });
});

test("a client of the 2026 protocol, which has no handshake, is served", async () => {
  // Every request states its protocol version and who is asking.
  const _meta = {
    [PROTOCOL_VERSION_META_KEY]: "2026-07-28",
    [CLIENT_INFO_META_KEY]: { name: "raw", version: "0" },
    [CLIENT_CAPABILITIES_META_KEY]: {},
  };
  await rawSession(async (send, receive) => {
    send({ id: 1, method: "server/discover", params: { _meta } });
    const discovered = (await receive()).result;
    assert.ok(discovered.supportedVersions.includes("2026-07-28"));
    assert.ok(discovered.instructions.includes("route_models"));
    send({ id: 2, method: "tools/list", params: { _meta } });
    assert.deepEqual((await receive()).result.tools.map((tool) => tool.name).sort(), TOOLS);
    send({
      id: 3,
      method: "tools/call",
      params: { name: "check_model", arguments: { model: "made-up-model-xyz" }, _meta },
    });
    assert.equal(JSON.parse((await receive()).result.content[0].text).verdict, "unknown");
  });
});

test("a catalog that cannot be loaded is reported by the tool, not by a crash", async () => {
  const broken = new Client({ name: "llm-hub-tests", version: "0" });
  await broken.connect(
    new StdioClientTransport({
      command: process.execPath,
      args: [BIN, "mcp", "--catalog", `${file}.missing`],
      env: serverEnv,
      stderr: "pipe",
    })
  );
  try {
    assert.equal((await broken.listTools()).tools.length, TOOLS.length);
    const result = await broken.callTool({ name: "list_strengths", arguments: {} });
    assert.equal(result.isError, true);
    assert.match(JSON.parse(result.content[0].text).error, /Could not read the catalog file/);
  } finally {
    await broken.close();
  }
});

test("a long-lived server reloads the catalog now and then, and keeps its copy if a reload fails", async () => {
  let clock = 0;
  const loads = [];
  const outcomes = ["first", new Error("offline"), "third"];
  const get = refreshing(
    async () => {
      const next = outcomes[loads.length];
      loads.push(clock);
      if (next instanceof Error) throw next;
      return next;
    },
    { every: 100, now: () => clock }
  );
  assert.deepEqual(await Promise.all([get(), get()]), ["first", "first"]);
  clock = 99;
  assert.equal(await get(), "first");
  assert.deepEqual(loads, [0], "one load serves concurrent and repeated calls");
  clock = 100;
  assert.equal(await get(), "first", "the failed reload keeps the copy in memory");
  clock = 150;
  assert.equal(await get(), "first");
  clock = 200;
  assert.equal(await get(), "third");
  assert.deepEqual(loads, [0, 100, 200]);

  const failing = refreshing(async () => {
    throw new Error("no catalog");
  });
  await assert.rejects(failing(), /no catalog/);
  await assert.rejects(failing(), /no catalog/);
});
