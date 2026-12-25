// The answers behind the MCP tools, on the made-up catalog.
import assert from "node:assert/strict";
import { test } from "node:test";

import { asOf } from "../../bin/catalog.mjs";
import { engine } from "../../bin/engine.mjs";
import * as tools from "../../bin/tools.mjs";
import { daysFrom, fakeCatalog, TODAY } from "./helpers.mjs";

const context = { catalog: asOf(fakeCatalog(), TODAY), site: "https://hub.example.test" };

test("plan_agent_team gives each role a model, the rule once per priority, and a routing table", () => {
  const team = tools.planAgentTeam(context, { lang: "zh" });
  assert.deepEqual(
    team.roles.map((item) => item.role),
    ["coder", "reader"]
  );
  assert.deepEqual(team.rules, { balanced: "zh:rule-balanced", budget: "zh:rule-budget" });
  assert.deepEqual(team.workload, context.catalog.reference_workload);
  const [coder, reader] = team.roles;
  assert.equal(coder.label, "zh:role-coder");
  assert.deepEqual(coder.strengths, ["coding"]);
  assert.equal(reader.pick.id, "zeta-mini", "budget takes the cheapest model with evidence");
  assert.ok(coder.explanation.every((line) => line.startsWith("zh:")));
  assert.deepEqual(Object.keys(team.routing.routes), ["coder", "reader"]);
  assert.equal(team.routing.routes.coder.model, coder.pick.id);
  for (const fallback of team.routing.routes.coder.fallbacks) assert.notEqual(fallback.provider, coder.pick.provider);
});

test("plan_agent_team keeps to the models the caller has and names the ids it did not recognise", () => {
  const team = tools.planAgentTeam(context, {
    roles: ["coder"],
    models: ["acme-small", "ACME-SMALL", "nope"],
    priority: "quality",
  });
  assert.deepEqual(
    team.roles.map((item) => [item.role, item.priority, item.pick.id]),
    [["coder", "quality", "acme-small"]]
  );
  assert.deepEqual(team.routing.routes.coder.fallbacks, []);
  assert.deepEqual(team.unresolved, ["nope"]);
  assert.throws(
    () => tools.planAgentTeam(context, { roles: ["coder", "wizard"] }),
    (error) => {
      assert.ok(error instanceof tools.ToolError);
      assert.match(error.message, /wizard.*coder, reader/);
      return true;
    }
  );
});

test("estimate_cost prices a workload cheapest first, or only the models asked for", () => {
  const table = tools.estimateCost(context, { input_tokens: 1_000_000, output_tokens: 0, requests_per_month: 2 });
  assert.deepEqual(table.workload, { input_tokens: 1_000_000, output_tokens: 0, requests: 2, cached_fraction: 0 });
  assert.deepEqual(
    table.data.map((row) => [row.id, row.cost.monthly_usd]),
    [
      ["zeta-mini", 1],
      ["acme-small", 2],
      ["zeta-pro", 10],
      ["acme-large", 20],
    ]
  );
  assert.equal(table.total, 4);
  assert.equal(tools.estimateCost(context, { input_tokens: 1000, output_tokens: 1000, limit: 1 }).data.length, 1);
  assert.deepEqual(
    tools
      .estimateCost(context, { input_tokens: 1000, output_tokens: 0, strengths: ["vision"] })
      .data.map((row) => row.id),
    ["zeta-mini", "acme-large"]
  );

  const chosen = tools.estimateCost(context, {
    input_tokens: 1_000_000,
    output_tokens: 1_000_000,
    models: ["Zeta-Pro", "nope", "gpt-4.1"],
  });
  assert.deepEqual(chosen.data, [
    {
      query: "Zeta-Pro",
      id: "zeta-pro",
      name: "ZETA-PRO",
      provider: "zeta",
      cost: {
        currency: "USD",
        tier: "standard",
        per_request: 20,
        monthly: 20000,
        monthly_usd: 20000,
        notes: [],
        warnings: [],
      },
    },
    { query: "nope", cost: null },
    { query: "gpt-4.1", id: "gpt-4.1", name: "GPT-4.1", provider: "legacyco", cost: null },
  ]);
});

test("list_lifecycle puts upcoming retirements first and explains each status once", () => {
  const calendar = tools.listLifecycle(context, { lang: "zh" });
  assert.equal(calendar.today, TODAY);
  assert.deepEqual(calendar.meaning, { deprecated: "zh:deprecated", retired: "zh:retired" });
  assert.deepEqual(calendar.data[0], {
    id: "gpt-4.1",
    name: "GPT-4.1",
    provider: "legacyco",
    status: "deprecated",
    deprecated: daysFrom(TODAY, -60),
    retires: daysFrom(TODAY, 30),
    days_left: 30,
    replaced_by: "acme-small",
  });
  assert.deepEqual(calendar.data.map((row) => row.id).sort(), ["drifter-1", "gpt-4.1", "old-model-20240101", "q7"]);
});

test("get_model returns one record in one language, by any spelling of the id", () => {
  const profile = tools.getModel(context, { model: "ACME/acme-large", lang: "zh" });
  assert.equal(profile.id, "acme-large");
  assert.equal(profile.summary, "zh:summary-acme-large");
  assert.equal(profile.page, "https://hub.example.test/models/acme-acme-large/");
  assert.deepEqual(profile.strengths[0], {
    dimension: "coding",
    label: "zh:label-coding",
    basis: "benchmark",
    summary: "zh:claim-acme-large-coding",
    evidence_url: "https://example.test/acme-large/coding",
    source_name: "Example source",
  });
  assert.deepEqual(profile.call, [{ channel: "acme-native", id: "acme-large", id_type: "fixed" }]);
  assert.equal(profile.price.tiers[0].input, 10);
  assert.equal(tools.getModel({ ...context, site: null }, { model: "acme-large" }).page, undefined);
  assert.throws(() => tools.getModel(context, { model: "nope" }), /No model matches 'nope'/);
});

test("search_models filters by text, provider and strength", () => {
  const search = (args) => tools.searchModels(context, args).data.map((card) => card.id);
  assert.deepEqual(search({ query: "ZETA" }), ["zeta-pro", "zeta-mini"]);
  assert.deepEqual(search({ provider: "acme" }), ["acme-large", "acme-small"]);
  assert.deepEqual(search({ strength: "vision" }), ["acme-large", "zeta-mini"]);
  assert.deepEqual(search({ query: "model" }), ["old-model-20240101"]);
  assert.deepEqual(search({ query: "model", include_stale: false }), []);
  assert.deepEqual(search({ limit: 2 }), ["acme-large", "acme-small"]);
  assert.equal(tools.searchModels(context, { limit: 2 }).total, context.catalog.models.length);
  const [card] = tools.searchModels(context, { query: "gpt-4.1", lang: "zh" }).data;
  assert.equal(card.summary, "zh:summary-gpt-4.1");
  assert.equal(card.retires, daysFrom(TODAY, 30));
  assert.equal(card.replaced_by, "acme-small");
  assert.throws(() => tools.searchModels(context, { strength: "telepathy" }), tools.ToolError);
});

test("list_strengths lists the ids the other tools accept", () => {
  const listing = tools.listStrengths(context, { lang: "zh" });
  assert.deepEqual(
    listing.dimensions.map((item) => [item.id, item.label, item.model_count]),
    [
      ["coding", "zh:label-coding", 3],
      ["vision", "zh:label-vision", 2],
      ["speed", "zh:label-speed", 0],
    ]
  );
  assert.deepEqual(
    listing.priorities.map((item) => item.id),
    ["quality", "balanced", "budget"]
  );
  assert.deepEqual(
    listing.roles.map((item) => item.id),
    ["coder", "reader"]
  );
  assert.deepEqual(
    listing.bases.map((item) => [item.id, item.weight]),
    [
      ["benchmark", 3],
      ["provider_declared", 2],
      ["rule_derived", 1],
    ]
  );
});

test("decide_model prices the caller's workload and links the model page", () => {
  const decision = tools.decideModel(context, {
    strengths: ["coding"],
    priority: "budget",
    input_tokens: 1_000_000,
    output_tokens: 0,
    requests_per_month: 1,
  });
  assert.equal(decision.pick.id, "acme-small");
  assert.equal(decision.pick.cost.monthly_usd, 1);
  assert.equal(decision.workload_is_reference, false);
  assert.equal(decision.pick.page, "https://hub.example.test/models/acme-acme-small/");
  assert.deepEqual(decision.explanation, ["en:cheapest_meeting_all"]);
  const kept = tools.decideModel(context, { strengths: ["coding"], provider: "zeta" });
  assert.equal(kept.pick.provider, "zeta");
  const none = tools.decideModel(context, { strengths: ["coding"], min_context: 10_000_000 });
  assert.equal(none.pick, null);
  assert.deepEqual(none.explanation, ["en:no_candidates"]);
});

test("route_models applies hard requirements and names what failed them", () => {
  const route = tools.routeModels(context, {
    models: ["acme-small", "zeta-mini", "gpt-4.1"],
    needs_image_input: true,
    lang: "zh",
  });
  assert.deepEqual(route.routing, { source: "LLM Hub", primary: "zeta-mini", fallbacks: [] });
  assert.deepEqual(
    route.excluded.map((item) => [item.query, item.reason, item.message]),
    [
      ["acme-small", "constraint", "zh:constraint zh:inputs"],
      ["gpt-4.1", "constraint", "zh:constraint zh:inputs"],
    ]
  );
  const leaving = tools.routeModels(context, { models: ["zeta-pro", "gpt-4.1"], strengths: ["coding"] });
  assert.deepEqual(
    leaving.fallbacks.map((item) => [item.query, item.flags, item.retires]),
    [["gpt-4.1", ["no_evidence", "deprecated"], daysFrom(TODAY, 30)]]
  );
  assert.deepEqual(leaving.fallbacks[0].notes, ["en:no_evidence", "en:deprecated"]);
});

test("texts missing from an older catalog fall back to their codes instead of failing", () => {
  const bare = { ...context, catalog: { ...context.catalog, texts: {}, priorities: [], bases: [] } };
  const decision = tools.decideModel(bare, { strengths: ["coding"], priority: "quality" });
  assert.equal(decision.rule, "quality");
  assert.ok(decision.explanation.includes("strongest_evidence"));
  assert.equal(tools.checkModel(bare, { model: "q7" }).message, "retired");
});

test("free-text tasks are mapped to strengths with the catalog's keywords", () => {
  const withKeywords = {
    ...context,
    catalog: { ...context.catalog, task_keywords: { coding: ["code"], vision: ["image"], unknown_strength: ["write"] } },
  };
  assert.deepEqual(tools.interpretTask(context, "write code"), [], "no keywords in the catalog");
  assert.deepEqual(tools.interpretTask(withKeywords, "write code"), ["coding"], "ids the catalog lacks are dropped");

  const decision = tools.decideModel(withKeywords, { task: "read this image", strengths: ["coding"] });
  assert.deepEqual(decision.interpreted_from_task, ["vision"]);
  assert.deepEqual(decision.wanted, ["coding", "vision"]);
  assert.equal(decision.note, undefined);
  assert.match(
    tools.routeModels(withKeywords, { models: ["acme-small"], task: "something else entirely" }).note,
    /`task` was not mapped/
  );
});

test("a monthly budget leaves out what costs more, in decide and in route", () => {
  const load = { input_tokens: 1_000_000, output_tokens: 0, requests_per_month: 2 };
  const free = tools.decideModel(context, { strengths: ["coding"], priority: "quality", ...load });
  assert.equal(free.pick.id, "acme-large");
  const capped = tools.decideModel(context, { strengths: ["coding"], priority: "quality", ...load, max_monthly_usd: 12 });
  assert.equal(capped.pick.id, "zeta-pro");

  const route = tools.routeModels(context, { models: ["acme-large", "zeta-pro"], ...load, max_monthly_usd: 12 });
  assert.equal(route.primary.id, "zeta-pro");
  assert.deepEqual(
    route.excluded.map((item) => [item.query, item.unmet, item.message]),
    [["acme-large", ["max_monthly_usd"], "en:constraint en:max_monthly_usd"]]
  );
});

test("route_models can hand back the order as gateway configuration", () => {
  const route = tools.routeModels(context, {
    models: ["zeta-pro", "acme-large"],
    strengths: ["coding"],
    priority: "quality",
    export: "openrouter",
    lang: "zh",
  });
  const chain = [route.primary.id, ...route.fallbacks.map((item) => item.id)];
  const body = JSON.parse(route.export.content);
  assert.deepEqual(
    body.models.map((id) => id.split("/").pop()),
    chain
  );
  assert.match(route.export.doc, /^https:\/\//);
  assert.ok(route.export.notes.length && route.export.notes.every((note) => typeof note === "string"));
  assert.match(route.export.notes.join(""), /[\u4e00-\u9fff]/, "notes follow the language asked for");
  assert.equal(tools.routeModels(context, { models: ["zeta-pro"] }).export, undefined);
  assert.equal(tools.routeModels(context, { models: ["nope"], export: "litellm" }).export, null);
  assert.throws(
    () => tools.routeModels(context, { models: ["zeta-pro"], export: "nope" }),
    (error) => error instanceof tools.ToolError && /nope.*litellm/.test(error.message)
  );
});

test("check_model says what moving to the replacement changes", () => {
  const leaving = tools.checkModel(context, { model: "gpt-4.1" });
  assert.equal(leaving.migration.to.id, "acme-small");
  assert.equal(leaving.migration.official, true);
  const codes = leaving.migration.brief.map((line) => line.code);
  assert.equal(codes[0], "target_official");
  assert.equal(codes.at(-1), "not_covered");
  assert.equal(leaving.migration.brief[0].text, "en:target_official ACME-SMALL");
  assert.ok(leaving.migration.brief.every((line) => ["info", "warn", "good"].includes(line.tone)));

  const adrift = tools.checkModel(context, { model: "drifter-1", lang: "zh" });
  assert.equal(adrift.migration.official, false);
  // Its own provider has nothing current, so the comparison is with the pick from every provider.
  assert.equal(adrift.migration.basis, "catalog");
  assert.match(adrift.migration.brief[0].text, /^zh:target_catalog /);
  assert.equal(tools.checkModel(context, { model: "acme-large" }).migration, undefined);

  const bare = { ...context, catalog: { ...context.catalog, texts: {} } };
  assert.deepEqual(tools.checkModel(bare, { model: "gpt-4.1" }).migration.brief, [], "an older catalog has no wording");
});

test("check_model says when the id is an alias and where the provider explains the retirement", () => {
  const catalog = fakeCatalog();
  catalog.texts.matched = { alias: { en: "alias {query}>{name}" }, name: { en: "name {id}" } };
  catalog.lifecycle_sources = { legacyco: { name: "Legacy notices", url: "https://legacy.example/deprecations" } };
  catalog.models.find((model) => model.id === "gpt-4.1").call.push({ channel: "legacyco-native", id: "gpt-latest", id_type: "alias" });
  const noted = { catalog: asOf(catalog, TODAY), site: null };
  const alias = tools.checkModel(noted, { model: "gpt-latest" });
  assert.equal(alias.matched_by, "alias");
  assert.equal(alias.match_note, "alias gpt-latest>GPT-4.1");
  assert.deepEqual(alias.notice, catalog.lifecycle_sources.legacyco);
  assert.equal(tools.checkModel(noted, { model: "GPT 4.1" }).match_note, "name gpt-4.1");
  const exact = tools.checkModel(noted, { model: "gpt-4.1" });
  assert.equal(exact.matched_by, "id");
  assert.equal(exact.match_note, undefined);
  assert.equal(tools.checkModel(noted, { model: "acme-large" }).notice, undefined);
  assert.equal(tools.checkModel(context, { model: "gpt-4.1" }).notice, undefined, "an older catalog names no source");
});

test("estimate_cost warns when a request sits on a price step", () => {
  const stepped = fakeCatalog();
  const large = stepped.models.find((model) => model.id === "acme-large");
  large.price.tiers = [
    { name: "short", conditions: { max_input_tokens: 200000 }, input: 10, cached: null, output: 30 },
    { name: "long", conditions: { min_input_tokens: 200001 }, input: 20, cached: null, output: 45 },
  ];
  const stepping = { catalog: asOf(stepped, TODAY), site: null };
  const priced = (input_tokens) =>
    tools.estimateCost(stepping, { input_tokens, output_tokens: 0, models: ["acme-large"] }).data[0].cost;
  assert.deepEqual(priced(1000).warnings, []);
  assert.equal(priced(180_000).warnings.length, 1);
  assert.match(priced(180_000).warnings[0], /^en:size_near /);
  assert.match(priced(300_000).warnings[0], /^en:size_above .* x2$/);
});
