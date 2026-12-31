// The commands that look after a model setup: brief and changes (what happened to the
// models in use), doctor (test them from this machine) and savings (from real usage).
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { after, before, test } from "node:test";

import { DoctorError, examine, plan, readEndpoints, renderPlan, renderReport } from "../../bin/doctor.mjs";
import { engine } from "../../bin/engine.mjs";
import { aggregate, parseCsv, readUsage, renderSavings, savings, SavingsError } from "../../bin/savings.mjs";
import { listChanges, reviewModels, routeModels, ToolError } from "../../bin/tools.mjs";
import { fakeCatalog, fakeModel, run, sampleIds, suppliedCatalog, tempDir, TODAY, writeCatalog } from "./helpers.mjs";

/* ---- A stand-in for an OpenAI-compatible endpoint ----------------------------------- */
const KEY = "test-key-never-printed";
let server;
let address;
const seen = [];

function reply(response, status, body, type = "application/json") {
  response.writeHead(status, { "content-type": type });
  response.end(typeof body === "string" ? body : JSON.stringify(body));
}

before(async () => {
  server = http.createServer((request, response) => {
    let text = "";
    request.on("data", (chunk) => (text += chunk));
    request.on("end", () => {
      const body = JSON.parse(text || "{}");
      seen.push({ url: request.url, model: body.model, auth: request.headers.authorization, body });
      if (request.headers.authorization !== `Bearer ${KEY}`) return reply(response, 401, { error: { message: "bad key" } });
      if (body.model === "gone") return reply(response, 404, { error: { message: "no such model" } });
      if (body.model === "strict" && "max_tokens" in body) {
        return reply(response, 400, { error: { message: "Unsupported parameter: use max_completion_tokens" } });
      }
      if (body.stream) {
        response.writeHead(200, { "content-type": "text/event-stream" });
        const words = ["ok", " and", " some", " more", " words", " to", " measure", " the", " rate", " of", " writing", " here"];
        let sent = 0;
        const timer = setInterval(() => {
          if (sent === words.length) {
            clearInterval(timer);
            response.end("data: [DONE]\n\n");
            return;
          }
          response.write(`data: ${JSON.stringify({ choices: [{ delta: { content: words[sent++] } }] })}\n\n`);
        }, 8);
        return undefined;
      }
      if (body.tools) {
        const message = body.model === "notools" ? { content: "It is noon." } : { tool_calls: [{ id: "1", type: "function", function: { name: "get_time", arguments: "{}" } }] };
        return reply(response, 200, { choices: [{ message }] });
      }
      return reply(response, 200, { choices: [{ message: { content: "red" } }] });
    });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  address = `http://127.0.0.1:${server.address().port}/v1`;
});

after(() => server.close());

const doctorCatalog = () =>
  fakeCatalog(TODAY, [fakeModel("good", { price: [2, 8], index: 100 }), fakeModel("notools", { price: [1, 2] }), fakeModel("strict", { price: [1, 2] })]);

test("doctor says what it would send and what it would cost before sending anything", () => {
  const endpoints = readEndpoints({ baseUrl: address, keyEnv: "GATEWAY_KEY", name: "gateway", models: ["good", "gone", "good"] });
  assert.deepEqual(endpoints[0].models, ["good", "gone"]);
  const before = seen.length;
  const outline = plan(doctorCatalog(), endpoints, {});
  assert.equal(seen.length, before);
  assert.deepEqual(outline.probes, ["ping", "tools"]);
  assert.equal(outline.requests, 4);
  // "good" is priced: (30 + 110) input and (64 + 64) output tokens at $2 and $8 a million.
  assert.equal(outline.estimated_usd, Number(((140 * 2 + 128 * 8) / 1e6).toFixed(6)));
  assert.equal(outline.unpriced_models, 1);
  const text = renderPlan(outline, "en");
  assert.match(text, /Would send 4 requests/);
  assert.match(text, /key from \$GATEWAY_KEY/);
  assert.match(text, /Nothing was sent\. Add --run/);
  assert.match(renderPlan(plan(doctorCatalog(), endpoints, { tools: false, vision: true }), "zh"), /还没有发送任何请求/);
});

test("doctor tests each model and reports what it found, never the key", async () => {
  const endpoints = readEndpoints({ baseUrl: address, keyEnv: "GATEWAY_KEY", name: "gateway", models: ["good", "notools", "strict", "gone", "gpt-4.1"] });
  const report = await examine(doctorCatalog(), endpoints, { env: { GATEWAY_KEY: KEY }, vision: true });
  const by = Object.fromEntries(report.results.map((item) => [item.id, item]));

  assert.equal(by.good.ok, true);
  assert.ok(by.good.first_token_ms >= 0 && by.good.total_ms >= by.good.first_token_ms);
  assert.equal(by.good.tools, true);
  assert.equal(by.good.vision, true);
  assert.equal(by.notools.tools, false);
  // A model that refuses max_tokens is asked again with max_completion_tokens.
  assert.equal(by.strict.ok, true);
  assert.ok(seen.some((call) => call.model === "strict" && "max_completion_tokens" in call.body));
  assert.equal(by.gone.ok, false);
  assert.match(by.gone.error, /HTTP 404: no such model/);
  assert.equal("tools" in by.gone, false);

  assert.deepEqual(by.good.catalog, { found: true, name: "GOOD", slug: "acme-good", verdict: "current", retires: null });
  assert.equal(by["gpt-4.1"].catalog.verdict, "deprecated");
  const codes = Object.fromEntries(report.warnings.map((item) => [item.code, item]));
  assert.equal(codes.single_endpoint.models, 5);
  assert.deepEqual(codes.unreachable.models, ["gone"]);
  assert.deepEqual(codes.leaving.models, ["gpt-4.1"]);

  assert.ok(!JSON.stringify(report).includes(KEY));
  assert.ok(seen.every((call) => call.url === "/v1/chat/completions"));
  const text = renderReport(report, "en", "health.json");
  assert.match(text, /DOWN {2}gone @gateway/);
  assert.match(text, /tools ok/);
  assert.match(text, /no tool call/);
  assert.match(text, /All 5 models go through http:\/\/127\.0\.0\.1/);
  assert.match(text, /llm-hub route --health health\.json/);
  assert.ok(!text.includes(KEY));
  assert.match(renderReport(report, "zh"), /不通 {2}gone/);
});

test("doctor refuses what it should not send", async () => {
  const catalog = doctorCatalog();
  const local = readEndpoints({ baseUrl: address, keyEnv: "GATEWAY_KEY", models: ["good"] });
  await assert.rejects(examine(catalog, local, { env: {} }), /environment variable GATEWAY_KEY is not set/);
  await assert.rejects(examine(catalog, local, { env: { GATEWAY_KEY: KEY }, maxUsd: 0.0000001 }), /over the limit/);
  const wrong = await examine(catalog, local, { env: { GATEWAY_KEY: "wrong" } });
  assert.match(wrong.results[0].error, /HTTP 401: bad key/);

  const plain = readEndpoints({ baseUrl: "http://gateway.example.test/v1", models: ["good"] });
  assert.throws(() => plan(catalog, plain, {}), DoctorError);
  assert.equal(plan(catalog, plain, { allowHttp: true }).requests, 2);
  assert.throws(() => readEndpoints({ models: ["good"] }), /--base-url/);
  assert.throws(() => readEndpoints({ baseUrl: address, models: [] }), /lists no models/);
  const file = path.join(tempDir(), "endpoints.json");
  writeFileSync(file, JSON.stringify({ endpoints: [{ name: "a", base_url: address, api_key_env: "A", models: ["good"] }, { name: "b", base_url: "https://b.example.test/v1", models: ["strict"] }] }));
  const two = readEndpoints({ file });
  assert.deepEqual(two.map((item) => [item.name, item.origin]), [["a", new URL(address).origin], ["b", "https://b.example.test"]]);
});

test("the doctor command plans by default, runs with --run, and its report feeds route", () => {
  const { file, catalog, env } = suppliedCatalog();
  const ids = sampleIds(catalog);
  const common = ["--catalog", file, "--base-url", address, "--key-env", "GATEWAY_KEY", "--name", "gateway"];
  const before = seen.length;
  const planned = run(["doctor", ...common, ids.first, ids.other], { env });
  assert.equal(planned.code, 0, planned.stderr);
  assert.match(planned.stdout, /Would send 4 requests/);
  assert.equal(seen.length, before);

  const out = path.join(tempDir(), "health.json");
  // run() is synchronous, so the stand-in server cannot answer it: point at a closed port
  // instead and check that an unreachable endpoint is reported, saved and exits 1.
  const closed = ["--catalog", file, "--base-url", "http://127.0.0.1:9/v1", "--name", "gateway"];
  const ran = run(["doctor", ...closed, ids.first, ids.other, "--run", "--no-tools", "--out", out], { env });
  assert.equal(ran.code, 1, ran.stderr);
  assert.match(ran.stdout, /DOWN/);
  const report = JSON.parse(readFileSync(out, "utf8"));
  assert.deepEqual(report.results.map((item) => item.ok), [false, false]);

  // A saved report with one model down: route leaves it out and shows the shared endpoint.
  report.results[0] = { id: ids.first, endpoint: "gateway", ok: true, first_token_ms: 300, tools: true };
  writeFileSync(out, JSON.stringify(report));
  const routed = run(["route", ids.first, ids.other, "--catalog", file, "--health", out, "--json"], { env });
  assert.equal(routed.code, 0, routed.stderr);
  const route = JSON.parse(routed.stdout);
  assert.equal(route.primary.query, ids.first);
  assert.equal(route.primary.endpoint, "gateway");
  assert.deepEqual(route.primary.observed, { ok: true, first_token_ms: 300, tools: true });
  assert.deepEqual(route.excluded.map((item) => [item.query, item.reason]), [[ids.other, "unreachable"]]);

  const missing = run(["doctor", "--catalog", file, ids.first], { env });
  assert.equal(missing.code, 2);
  assert.match(missing.stderr, /--base-url/);
});

/* ---- route: endpoints, reasons and the three orders ---------------------------------- */
test("route says why each step stands where it does and warns about a shared endpoint", () => {
  const catalog = fakeCatalog();
  const context = { catalog };
  const models = ["acme-large", "acme-small", "zeta-pro"];
  const plainRoute = routeModels(context, { models, strengths: ["coding"], priority: "quality" });
  assert.deepEqual([plainRoute.primary, ...plainRoute.fallbacks].map((step) => step.query), ["acme-large", "zeta-pro", "acme-small"]);
  assert.deepEqual(plainRoute.primary.placement, ["en:rule_first"]);
  assert.equal(plainRoute.fallbacks[0].rank, 2);
  assert.deepEqual(Object.keys(plainRoute.orders), ["quality", "balanced", "budget"]);
  assert.deepEqual(plainRoute.orders.quality, ["acme-large", "zeta-pro", "acme-small"]);

  const shared = routeModels(context, { models, strengths: ["coding"], endpoints: { gateway: models }, lang: "zh" });
  assert.deepEqual(shared.warnings.map((item) => item.message), ["zh:single_endpoint gateway"]);
  assert.ok(shared.fallbacks.every((step) => step.flags.includes("same_endpoint") && step.endpoint === "gateway"));

  // Two endpoints: the first fallback leaves the primary's endpoint, and says so.
  const split = routeModels(context, { models, strengths: ["coding"], priority: "quality", endpoints: { a: ["acme-large", "zeta-pro"], b: ["acme-small"] } });
  assert.equal(split.fallbacks[0].query, "acme-small");
  assert.deepEqual(split.fallbacks[0].placement, ["en:moved_up 3 en:endpoint [zeta-pro]"]);
  const down = routeModels(context, { models, unreachable: ["zeta-pro"] });
  assert.deepEqual(down.excluded.map((item) => [item.query, item.message]), [["zeta-pro", "en:unreachable"]]);

  const { file, env } = suppliedCatalog();
  const ids = sampleIds(suppliedCatalog().catalog);
  const text = run(["route", ids.first, ids.other, "--catalog", file, "--same-endpoint"], { env });
  assert.equal(text.code, 0, text.stderr);
  assert.match(text.stdout, /@one endpoint/);
  assert.match(text.stdout, /\* /);
  const bad = run(["route", ids.first, "--catalog", file, "--endpoint", "nolabel"], { env });
  assert.equal(bad.code, 2);
  assert.match(bad.stderr, /label=id,id/);
});

/* ---- brief and changes ---------------------------------------------------------------- */
const event = (type, slug, date, id) => ({ id, date, type, model: { id: slug, slug, name: slug, provider: "", provider_name: "" }, before: null, after: null, summary: { en: `${type} en`, zh: `${type} zh` } });

test("brief reports only the caller's models, with what changed for them", () => {
  const catalog = fakeCatalog();
  catalog.changes = [event("price_changed", "acme-acme-large", "2030-06-10", "e1"), event("price_changed", "acme-acme-large", "2030-01-02", "e2"), event("model_added", "zeta-zeta-mini", "2030-06-12", "e3"), event("price_changed", "zeta-zeta-pro", "2030-06-11", "e4")];
  const context = { catalog };
  const result = reviewModels(context, { models: ["acme-large", "gpt-4.1", "nope", "zeta-pro"], since: "2030-06-01" });
  const by = Object.fromEntries(result.items.map((item) => [item.query, item]));
  assert.equal(result.attention, true);
  assert.equal(result.headline, "en:attention 2/4");
  assert.deepEqual(by["acme-large"].findings.map((item) => [item.code, item.message]), [["changed", "en:changed 2030-06-10 price_changed en"]]);
  assert.equal(by["gpt-4.1"].findings[0].code, "deprecated");
  assert.match(by["gpt-4.1"].findings[0].message, /^en:deprecated \d{4}-\d{2}-\d{2} 30en:official acme-small$/);
  assert.deepEqual(by.nope.findings.map((item) => item.message), ["en:unknown"]);
  // New models: only from providers in use and not already on the list.
  assert.deepEqual(result.new_models.map((entry) => [entry.model.id, entry.message]), [["zeta-mini", "en:new_model 2030-06-12 model_added en"]]);
  assert.throws(() => reviewModels(context, { models: ["acme-large"], since: "soon" }), ToolError);

  const changes = listChanges(context, { since: "2030-06-01", lang: "zh" });
  assert.deepEqual(changes.data.map((item) => [item.date, item.summary]), [["2030-06-10", "price_changed zh"], ["2030-06-12", "model_added zh"], ["2030-06-11", "price_changed zh"]]);
  assert.equal(listChanges(context, { models: ["zeta-pro"] }).data.length, 1);

  // A catalog saved before it carried changes still reports the state, and says what is missing.
  const old = fakeCatalog();
  delete old.changes;
  const quiet = reviewModels({ catalog: old }, { models: ["acme-small"] });
  assert.equal(quiet.attention, false);
  assert.match(quiet.note, /no change history/);
});

test("the brief and changes commands print, and brief can fail a job", () => {
  const { file, catalog, env } = suppliedCatalog();
  const ids = sampleIds(catalog);
  const brief = run(["brief", ids.first, ids.deprecated, "not-a-model", "--catalog", file], { env });
  assert.equal(brief.code, 0, brief.stderr);
  assert.ok(brief.stdout.includes(`${ids.first} →`) && brief.stdout.includes(`${ids.deprecated} →`));
  assert.match(brief.stdout, /^ {2}! /m);
  const failing = run(["brief", ids.deprecated, "--catalog", file, "--fail-on-attention", "--json"], { env });
  assert.equal(failing.code, 1);
  assert.equal(JSON.parse(failing.stdout).attention, true);
  const fine = run(["brief", ids.first, "--catalog", file, "--fail-on-attention", "--lang", "zh"], { env });
  assert.equal(fine.code, 0, fine.stderr);
  assert.equal(run(["brief", "--catalog", file], { env }).code, 2);
  assert.equal(run(["brief", ids.first, "--since", "soon", "--catalog", file], { env }).code, 2);
  const changes = run(["changes", "--catalog", file, "--json"], { env });
  assert.equal(changes.code, 0, changes.stderr);
  assert.ok(Array.isArray(JSON.parse(changes.stdout).data));
});

/* ---- savings --------------------------------------------------------------------------- */
test("a usage export is read whatever its columns are called", () => {
  assert.deepEqual(parseCsv('a,b\r\n"x, y","say ""hi"""\n\n1,2'), [["a", "b"], ["x, y", 'say "hi"'], ["1", "2"]]);
  const csv = "Model,prompt_tokens,completion_tokens,cost\nacme-large,\"1,000,000\",200000,12.5\nacme-large,500000,100000,6\nzeta-pro,10,20,\n";
  const { usage, has_cost: hasCost } = aggregate(readUsage(csv));
  assert.equal(hasCost, true);
  assert.deepEqual(usage, [
    { model: "acme-large", input_tokens: 1500000, output_tokens: 300000, cached_tokens: 0, requests: 2, cost_usd: 18.5 },
    { model: "zeta-pro", input_tokens: 10, output_tokens: 20, cached_tokens: 0, requests: 1, cost_usd: 0 },
  ]);
  const json = aggregate(readUsage(JSON.stringify([{ model_id: "a", input: 5, output: 6, requests: 3 }])));
  assert.deepEqual(json.usage[0], { model: "a", input_tokens: 5, output_tokens: 6, cached_tokens: 0, requests: 3, cost_usd: 0 });
  const lines = aggregate(readUsage('{"model":"a","input_tokens":1,"output_tokens":2}\n{"model":"a","input_tokens":3,"output_tokens":4}'));
  assert.equal(lines.usage[0].input_tokens, 4);
  const named = aggregate(readUsage("name,in,out\na,1,2\n"), { model: "name", input: "in", output: "out" });
  assert.equal(named.usage[0].output_tokens, 2);
  assert.throws(() => aggregate(readUsage("name,in,out\na,1,2\n")), /Could not find the model column/);
  assert.throws(() => aggregate(readUsage("model,input,output\na,1,2\n"), { model: "nope" }), /no column named "nope"/);
  assert.throws(() => readUsage(""), SavingsError);
});

test("savings names a cheaper model only when it is no weaker on record", () => {
  const catalog = fakeCatalog(TODAY, [
    fakeModel("peer", { provider: "peerco", strengths: { coding: "benchmark" }, price: [2, 6], index: 150, inputs: ["text", "image"] }),
    fakeModel("cheap-weak", { provider: "peerco", strengths: { coding: "benchmark" }, price: [0.1, 0.2], index: 90, inputs: ["text", "image"] }),
    fakeModel("cheap-blind", { provider: "peerco", strengths: { coding: "benchmark" }, price: [0.2, 0.4], index: 160 }),
  ]);
  const usage = [
    { model: "acme-large", input_tokens: 30_000_000, output_tokens: 10_000_000, requests: 10_000 },
    { model: "zeta-mini", input_tokens: 1_000_000, output_tokens: 1_000_000, requests: 1000 },
    { model: "who-knows", input_tokens: 1, output_tokens: 1, requests: 1 },
  ];
  const result = savings(catalog, usage, { days: 30 });
  const by = Object.fromEntries(result.rows.map((row) => [row.query, row]));
  // acme-large: $10 and $30 a million → $600; "peer" has the same index and inputs at $2 and $6 → $120.
  assert.equal(by["acme-large"].monthly_usd, 600);
  assert.deepEqual(by["acme-large"].alternative, { id: "peer", slug: "peerco-peer", name: "PEER", provider_name: "Peerco", index: 150, monthly_usd: 120, saving_usd: 480, saving_percent: 80 });
  // Lower on the index, or unable to take images: never offered.
  assert.notEqual(by["acme-large"].alternative.id, "cheap-weak");
  assert.notEqual(by["acme-large"].alternative.id, "cheap-blind");
  assert.equal(by["zeta-mini"].reason, "unmeasured");
  assert.equal(by["who-knows"].reason, "unknown");
  assert.deepEqual(result.totals, { monthly_usd: 601.5, after_usd: 121.5, saving_usd: 480, saving_percent: 79 });
  assert.deepEqual(result.not_priced, ["who-knows"]);

  // Naming a strength the candidate has weaker evidence for rules it out.
  const vision = savings(catalog, usage.slice(0, 1), { strengths: ["vision"] });
  assert.equal(vision.rows[0].alternative, null);
  assert.equal(vision.rows[0].reason, "already_cheapest");
  const coding = savings(catalog, usage.slice(0, 1), { strengths: ["coding"] });
  assert.equal(coding.rows[0].alternative.id, "peer");
  // A week of usage is scaled to a month.
  assert.equal(savings(catalog, usage.slice(0, 1), { days: 7 }).rows[0].monthly_usd, round2((600 * 30) / 7));
  assert.throws(() => savings(catalog, usage, { strengths: ["telepathy"] }), /Unsupported strength/);
  assert.throws(() => savings(catalog, usage, { days: 0 }), /--days/);

  const text = renderSavings(result, "en");
  assert.match(text, /about \$601\.50 a month/);
  assert.match(text, /could be PEER \(peer\): \$120\.00 \/ month, 80% less; index 150 against 150/);
  assert.match(text, /does not show the candidate does your work as well/);
  assert.match(renderSavings(result, "zh"), /切换前请用自己的样例验证/);
});

const round2 = (value) => Number(value.toFixed(2));

test("the savings command reads a file and prints the comparison", () => {
  const directory = tempDir();
  const catalogFile = writeCatalog(fakeCatalog(TODAY, [fakeModel("peer", { provider: "peerco", price: [2, 6], index: 150, inputs: ["text", "image"] })]), directory);
  const usageFile = path.join(directory, "usage.csv");
  writeFileSync(usageFile, "model,input_tokens,output_tokens,requests\nacme-large,7000000,2333333,2333\n");
  const env = { LLM_HUB_TODAY: TODAY };
  const done = run(["savings", usageFile, "--catalog", catalogFile, "--days", "7"], { env });
  assert.equal(done.code, 0, done.stderr);
  assert.match(done.stdout, /could be PEER/);
  const json = run(["savings", usageFile, "--catalog", catalogFile, "--json"], { env });
  assert.equal(JSON.parse(json.stdout).rows[0].alternative.id, "peer");
  assert.equal(run(["savings", "--catalog", catalogFile], { env }).code, 2);
  assert.equal(run(["savings", path.join(directory, "missing.csv"), "--catalog", catalogFile], { env }).code, 2);
  assert.ok(engine.match);
});
