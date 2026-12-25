// check, decide and route against a catalog file. The ids come from the catalog in
// use (the real one under pytest, a made-up one otherwise), never from memory.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

import { ROOT, run, sampleIds, suppliedCatalog } from "./helpers.mjs";

const { file, catalog, env } = suppliedCatalog();
const ids = sampleIds(catalog);
const cli = (...args) => run([...args, "--catalog", file], { env });
const json = (...args) => {
  const done = cli(...args, "--json");
  assert.equal(done.code, 0, done.stderr);
  return JSON.parse(done.stdout);
};
const model = (id) => catalog.models.find((item) => item.id === id);
const inService = new Set(
  catalog.models.filter((item) => ["active", "preview"].includes(item.status)).map((item) => item.id)
);

test("--version prints the package version and --help lists every command", () => {
  const { version } = JSON.parse(readFileSync(path.join(ROOT, "package.json"), "utf8"));
  assert.equal(run(["--version"]).stdout, `${version}\n`);
  assert.equal(run(["-v"]).stdout, `${version}\n`);
  const help = run(["--help"]);
  assert.equal(help.code, 0);
  for (const word of [
    "scan",
    "check",
    "decide",
    "route",
    "mcp",
    "--catalog",
    "--lang",
    "--json",
    "--fail-on",
    "--fail-within-days",
    "--github",
  ]) {
    assert.ok(help.stdout.includes(word), word);
  }
  assert.equal(run(["help"]).stdout, help.stdout);
});

test("a missing or unknown command is a usage error", () => {
  for (const args of [
    [],
    ["frobnicate"],
    ["check"],
    ["route"],
    ["decide", "stray"],
    ["decide", "--priority", "cheapest"],
    ["check", "x", "--lang", "fr"],
  ]) {
    const done = run(args, { env });
    assert.equal(done.code, 2, args.join(" "));
    assert.match(done.stderr, /^llm-hub: .+\nRun `llm-hub --help` for usage\.\n$/);
    assert.equal(done.stdout, "");
  }
});

test("check reports an unknown id with the catalog's wording", () => {
  const result = json("check", "definitely-not-a-model-xyz");
  assert.deepEqual(result, {
    query: "definitely-not-a-model-xyz",
    found: false,
    verdict: "unknown",
    message: catalog.texts.verdicts.unknown.en,
  });
  const text = cli("check", "definitely-not-a-model-xyz", "--lang", "zh");
  assert.equal(text.stdout, `definitely-not-a-model-xyz：${catalog.texts.verdicts.unknown.zh}\n`);
});

test("check accepts a model in service and says it is current or unverified", () => {
  const result = json("check", ids.first);
  assert.equal(result.found, true);
  assert.ok(["current", "unverified"].includes(result.verdict));
  assert.equal(result.message, catalog.texts.verdicts[result.verdict].en);
  assert.equal(result.model.id, ids.first);
  assert.equal(result.callable, true);
});

test("check on a deprecated id gives dates, the replacement and what to use instead", (t) => {
  if (!ids.deprecated) return t.skip("no deprecated model in this catalog");
  const expected = model(ids.deprecated);
  const result = json("check", ids.deprecated, "--lang", "zh");
  assert.equal(result.verdict, "deprecated");
  assert.equal(result.message, catalog.texts.verdicts.deprecated.zh);
  assert.equal(result.retires, expected.retires);
  assert.equal(result.replaced_by, expected.replaced_by);
  if (expected.retires) assert.ok(result.days_left > 0);
  const instead = result.alternatives.pick;
  assert.ok(inService.has(instead.id) && instead.id !== ids.deprecated);
  assert.ok(result.alternatives.explanation.every((line) => typeof line === "string" && line.length));

  const text = cli("check", ids.deprecated).stdout;
  assert.ok(text.includes(catalog.texts.verdicts.deprecated.en));
  assert.ok(text.includes(expected.name));
  if (expected.retires) assert.ok(text.includes(expected.retires));
  if (expected.replaced_by) assert.ok(text.includes(expected.replaced_by));
  assert.ok(text.includes(instead.name));
});

test("check on a retired id says calls fail", (t) => {
  if (!ids.retired) return t.skip("no retired model in this catalog");
  const result = json("check", ids.retired);
  assert.equal(result.verdict, "retired");
  assert.equal(result.callable, false);
  assert.ok(cli("check", ids.retired).stdout.includes(catalog.texts.verdicts.retired.en));
});

test("decide returns one model in service, its evidence in one language and the rule that chose it", () => {
  const strength = catalog.dimensions.find((dimension) =>
    catalog.models.some(
      (item) =>
        inService.has(item.id) && !item.archived && item.strengths.some((claim) => claim.dimension === dimension.id)
    )
  ).id;
  for (const lang of ["en", "zh"]) {
    for (const priority of ["quality", "balanced", "budget"]) {
      const decision = json("decide", "--strength", strength, "--priority", priority, "--lang", lang);
      assert.equal(decision.priority, priority);
      assert.deepEqual(decision.wanted, [strength]);
      assert.equal(decision.rule, catalog.priorities.find((item) => item.id === priority).rule[lang]);
      assert.ok(inService.has(decision.pick.id), decision.pick.id);
      assert.ok(decision.explanation.length && decision.explanation.every((line) => typeof line === "string"));
      assert.equal(decision.explanation.length, decision.reasons.length);
      const claim = decision.pick.matched.find((item) => item.dimension === strength);
      const source = model(decision.pick.id).strengths.find(
        (item) => item.dimension === strength && item.basis === claim.basis
      );
      assert.equal(claim.summary, source.summary[lang] ?? source.summary.en);
      assert.ok(claim.evidence_url.startsWith("https://"));
      for (const other of decision.fallbacks) assert.notEqual(other.provider, decision.pick.provider);
      assert.ok(decision.ranking.length <= 5 && decision.ranking[0].id === decision.pick.id);
    }
  }
});

test("decide without strengths still answers, and budget never costs more than quality", () => {
  const quality = json("decide", "--priority", "quality");
  const budget = json("decide", "--priority", "budget");
  assert.equal(quality.coverage, "unrequested");
  assert.equal(quality.workload_is_reference, true);
  if (quality.pick.cost && budget.pick.cost) {
    assert.ok(budget.pick.cost.monthly_usd <= quality.pick.cost.monthly_usd);
  }
});

test("decide prints a readable answer", () => {
  const decision = json("decide", "--priority", "quality");
  const text = cli("decide", "--priority", "quality").stdout;
  assert.ok(text.startsWith(`${decision.pick.name} (${decision.pick.provider_name}) · ${decision.pick.id}\n`));
  assert.ok(text.includes(`Rule: ${decision.rule}`));
  for (const line of decision.explanation) assert.ok(text.includes(`  - ${line}`));
  const chinese = cli("decide", "--priority", "quality", "--lang", "zh").stdout;
  assert.ok(chinese.includes(`规则：${catalog.priorities.find((item) => item.id === "quality").rule.zh}`));
});

test("decide rejects a strength the catalog does not have and lists the ones it has", () => {
  const done = cli("decide", "--strength", "telepathy");
  assert.equal(done.code, 2);
  assert.ok(done.stderr.includes("telepathy"));
  for (const dimension of catalog.dimensions) assert.ok(done.stderr.includes(dimension.id));
});

test("decide accepts --task and says when the text was not understood", () => {
  const decision = json("decide", "--task", "zzzz qqqq");
  assert.deepEqual(decision.interpreted_from_task, []);
  assert.match(decision.note, /`task` was not mapped/);
  assert.ok(inService.has(decision.pick.id));
});

test("route orders only the models given and reports the rest", (t) => {
  if (!ids.other) return t.skip("this catalog has models in service from one provider only");
  const gateway = `somewhere/${ids.other}`;
  const given = [ids.first, gateway, "made-up-model-xyz", ...(ids.retired ? [ids.retired] : [])];
  const route = json("route", ...given);
  const chain = [route.routing.primary, ...route.routing.fallbacks];
  assert.deepEqual([...chain].sort(), [ids.first, gateway].sort(), "the caller's own spellings come back");
  assert.equal(route.primary.query, route.routing.primary);
  assert.notEqual(route.fallbacks[0].provider, route.primary.provider);
  assert.equal(route.rule, catalog.priorities.find((item) => item.id === "balanced").rule.en);
  assert.ok(route.explanation.every((line) => typeof line === "string" && line.length));

  const excluded = Object.fromEntries(route.excluded.map((item) => [item.query, item]));
  assert.equal(excluded["made-up-model-xyz"].reason, "unknown");
  assert.equal(excluded["made-up-model-xyz"].message, catalog.texts.route.excluded.unknown.en);
  if (ids.retired) assert.equal(excluded[ids.retired].reason, "retired");
  assert.deepEqual(route.warnings, []);

  const text = cli("route", ...given).stdout;
  assert.ok(text.startsWith(`1. ${route.routing.primary} → ${route.primary.name}`));
  assert.ok(text.includes(`2. ${route.routing.fallbacks[0]} → `));
  assert.ok(text.includes(`made-up-model-xyz: ${catalog.texts.route.excluded.unknown.en}`));
});

test("route warns when there is nothing to fall back to", () => {
  const route = json("route", ids.first, "--lang", "zh");
  assert.deepEqual(route.routing, { source: "LLM Hub", primary: ids.first, fallbacks: [] });
  assert.deepEqual(
    route.warnings.map((item) => item.code),
    ["no_fallback"]
  );
  assert.equal(route.warnings[0].message, catalog.texts.route.warnings.no_fallback.zh);
  assert.notEqual(route.suggestion?.provider, route.primary.provider);
});

test("route with nothing usable explains why instead of failing", () => {
  const route = json("route", "made-up-model-xyz");
  assert.equal(route.primary, null);
  assert.equal(route.routing, null);
  assert.deepEqual(route.explanation, [catalog.texts.reasons.no_candidates.en]);
  assert.ok(cli("route", "made-up-model-xyz").stdout.includes(catalog.texts.reasons.no_candidates.en));
});
