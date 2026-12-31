// Shared by the Node tests: a small made-up catalog, temp directories and a CLI runner.
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const BIN = path.join(ROOT, "bin", "llm-hub.mjs");
export const TODAY = "2030-06-15";

export function daysFrom(today, offset) {
  return new Date(Date.parse(`${today}T00:00:00Z`) + offset * 86400000).toISOString().slice(0, 10);
}

// Texts name their own code and language, so a test can tell where a sentence came from.
const say = (code, slots = "") => ({ en: `en:${code}${slots}`, zh: `zh:${code}${slots}` });
const table = (codes, slots = {}) => Object.fromEntries(codes.map((code) => [code, say(code, slots[code])]));

export function fakeModel(id, fields = {}) {
  const { provider = "acme", strengths = {}, price, ids = [id], ...rest } = fields;
  return {
    id,
    slug: `${provider}-${id.replace(/[^a-z0-9]+/g, "-")}`,
    name: id.toUpperCase(),
    provider,
    provider_name: provider[0].toUpperCase() + provider.slice(1),
    family: "Fake",
    summary: say(`summary-${id}`),
    status: "active",
    archived: false,
    fresh: "fresh",
    verified: "2030-06-01",
    released: "2030-01-01",
    deprecated: null,
    retires: null,
    replaced_by: null,
    context: 200000,
    max_output: 8000,
    inputs: ["text"],
    features: [],
    capabilities: [],
    weights: "closed",
    license: null,
    price: price
      ? {
          currency: "USD",
          tiers: [{ name: "standard", conditions: {}, input: price[0], cached: null, output: price[1] }],
        }
      : null,
    strengths: Object.entries(strengths).map(([dimension, basis]) => ({
      dimension,
      basis,
      summary: say(`claim-${id}-${dimension}`),
      evidence_url: `https://example.test/${id}/${dimension}`,
      source_name: "Example source",
    })),
    benchmarks: [],
    index: null,
    call: ids.map((value) => ({ channel: `${provider}-native`, id: value, id_type: "fixed" })),
    ...rest,
  };
}

/**
 * Four models in service from two providers, and four that are leaving:
 * `gpt-4.1` deprecated with 30 days left, `old-model-20240101` retired 100 days ago,
 * `q7` retired (a two-character id) and `drifter-1` deprecated with no date or replacement.
 */
export function fakeCatalog(today = TODAY, extra = []) {
  const leaving = { status: "retired", archived: true, fresh: "stale" };
  return {
    generated_at: `${today}T00:00:00+00:00`,
    today,
    dimensions: ["coding", "vision", "speed"].map((id) => ({
      id,
      group: "quality",
      label: say(`label-${id}`),
      description: say(`about-${id}`),
    })),
    groups: [{ id: "quality", label: say("group-quality") }],
    bases: [
      { id: "benchmark", label: say("basis-benchmark"), weight: 3 },
      { id: "provider_declared", label: say("basis-declared"), weight: 2 },
      { id: "rule_derived", label: say("basis-derived"), weight: 1 },
    ],
    priorities: ["quality", "balanced", "budget"].map((id) => ({
      id,
      label: say(`priority-${id}`),
      rule: say(`rule-${id}`),
    })),
    roles: [
      {
        id: "coder",
        label: say("role-coder"),
        description: say("about-coder"),
        strengths: ["coding"],
        priority: "balanced",
      },
      {
        id: "reader",
        label: say("role-reader"),
        description: say("about-reader"),
        strengths: ["vision"],
        priority: "budget",
      },
    ],
    benchmarks: [],
    general_index: "fake-index",
    texts: {
      reasons: table(
        [
          "no_candidates",
          "no_evidence",
          "only_deprecated",
          "partial_coverage",
          "strongest_evidence",
          "highest_index",
          "tied_recent",
          "cheapest_in_top_tier",
          "top_tier",
          "cheapest_meeting_all",
          "cheapest_among_strongest",
          "no_prices",
          "unpriced_skipped",
        ],
        { partial_coverage: " {matched}/{wanted}", highest_index: " {index}/{tied}", unpriced_skipped: " {count}" }
      ),
      cost_notes: table(["tiered", "peak_pricing", "starting_price", "converted"]),
      verdicts: table(["current", "unverified", "deprecated", "retired", "unknown"]),
      route: {
        flags: table(["no_evidence", "deprecated", "unverified", "same_provider", "same_endpoint"]),
        excluded: table(["unknown", "retired", "constraint", "unreachable"], { constraint: " {unmet}", unreachable: "{detail}" }),
        why: table(["rule_first", "rule_order", "moved_up", "moved_back", "less_coverage"], {
          rule_order: " {rank}",
          moved_up: " {rank} {spread} [{past}]",
          moved_back: " {rank}",
          less_coverage: " {matched}/{best}",
        }),
        spread: table(["provider", "endpoint"]),
        constraints: table([
          "min_context",
          "inputs",
          "features",
          "open_weights",
          "max_input_price",
          "provider",
          "exclude",
          "only",
          "max_monthly_usd",
        ]),
        warnings: table(["no_fallback", "single_provider", "single_endpoint"], { single_endpoint: " {endpoint}" }),
      },
      review: {
        findings: table(
          ["unknown", "retired", "deprecated", "deprecated_undated", "legacy", "announced", "unverified", "alias", "changed", "successor", "successor_cheaper", "cheaper_peer"],
          {
            retired: "{target}",
            deprecated: " {retires} {days_left}{target}",
            deprecated_undated: "{target}",
            legacy: "{target}",
            changed: " {date} {summary}",
            successor: " {id} {to}>{from}",
            successor_cheaper: " {id} {to}>{from} -{saving}%",
            cheaper_peer: " {id} {to}>={from} -{saving}%",
          }
        ),
        targets: table(["official", "same_provider", "catalog"], { official: " {id}", same_provider: " {id}", catalog: " {id}" }),
        summary: table(["attention", "clear", "new_model"], { attention: " {need_attention}/{models}", clear: " {models}", new_model: " {date} {summary}" }),
      },
      cliffs: table(["size_above", "size_near", "date", "peak"], {
        size_above: " {at} x{input_factor}",
        size_near: " {at} x{input_factor}",
        date: " {from} {days}",
      }),
      migration: table(
        [
          "target_official",
          "target_same_provider",
          "target_catalog",
          "price",
          "price_same",
          "price_unknown",
          "cost",
          "context_smaller",
          "context_larger",
          "output_smaller",
          "output_larger",
          "inputs_lost",
          "features_lost",
          "strengths_lost",
          "inputs_gained",
          "features_gained",
          "strengths_gained",
          "index",
          "not_covered",
        ],
        {
          target_official: " {to}",
          target_same_provider: " {to}",
          target_catalog: " {to}",
          price: " {input_from}>{input_to} x{input_factor}",
          cost: " {from}>{to} x{factor}",
          strengths_lost: " {items}",
          strengths_gained: " {items}",
        }
      ),
      inputs: table(["text", "image"]),
      features: table(["tool_calling"]),
    },
    changes: [],
    reference_workload: { input_tokens: 3000, output_tokens: 1000, requests: 1000, cached_fraction: 0 },
    reference_rates: { USD: 1, CNY: 7 },
    models: [
      fakeModel("acme-large", {
        strengths: { coding: "benchmark", vision: "provider_declared" },
        price: [10, 30],
        index: 150,
        inputs: ["text", "image"],
      }),
      fakeModel("acme-small", { strengths: { coding: "provider_declared" }, price: [1, 3], index: 120 }),
      fakeModel("zeta-pro", { provider: "zeta", strengths: { coding: "benchmark" }, price: [5, 15], index: 140 }),
      fakeModel("zeta-mini", {
        provider: "zeta",
        strengths: { vision: "rule_derived" },
        price: [0.5, 1],
        inputs: ["text", "image"],
      }),
      fakeModel("gpt-4.1", {
        provider: "legacyco",
        status: "deprecated",
        archived: true,
        fresh: "stale",
        deprecated: daysFrom(today, -60),
        retires: daysFrom(today, 30),
        replaced_by: "acme-small",
      }),
      fakeModel("old-model-20240101", {
        ...leaving,
        provider: "legacyco",
        deprecated: daysFrom(today, -400),
        retires: daysFrom(today, -100),
        replaced_by: "zeta-pro",
      }),
      fakeModel("q7", { ...leaving, provider: "legacyco", retires: daysFrom(today, -10), replaced_by: "zeta-mini" }),
      fakeModel("drifter-1", {
        provider: "legacyco",
        status: "deprecated",
        archived: true,
        fresh: "stale",
        deprecated: daysFrom(today, -5),
      }),
      ...extra,
    ],
  };
}

const temporary = [];
process.on("exit", () => {
  for (const directory of temporary) rmSync(directory, { recursive: true, force: true });
});

/** A fresh directory that is removed again when the test process ends. */
export function tempDir(prefix = "llm-hub-test-") {
  temporary.push(mkdtempSync(path.join(os.tmpdir(), prefix)));
  return temporary.at(-1);
}

/** Write files given as { "relative/path": content } under `directory`. */
export function writeTree(directory, files) {
  for (const [name, content] of Object.entries(files)) {
    const target = path.join(directory, name);
    mkdirSync(path.dirname(target), { recursive: true });
    writeFileSync(target, content);
  }
  return directory;
}

export function writeCatalog(catalog, directory = tempDir()) {
  const file = path.join(directory, "catalog.json");
  writeFileSync(file, JSON.stringify(catalog));
  return file;
}

/** Run the CLI in a child process, with its catalog cache kept out of the user's own. */
export function run(args, { cwd = ROOT, env = {} } = {}) {
  const done = spawnSync(process.execPath, [BIN, ...args], {
    cwd,
    encoding: "utf8",
    env: { LLM_HUB_CACHE_DIR: path.join(os.tmpdir(), "llm-hub-test-cache"), ...process.env, ...env },
  });
  return { code: done.status, stdout: done.stdout, stderr: done.stderr };
}

/**
 * The catalog the command tests run against: the one named by LLM_HUB_CATALOG (the
 * pytest wrapper writes the real one there) or the made-up one. Tests take the ids
 * they need from whichever it is, so they hold for any catalog.
 */
export function suppliedCatalog() {
  const given = process.env.LLM_HUB_CATALOG;
  if (given) return { file: given, catalog: JSON.parse(readFileSync(given, "utf8")), env: {} };
  const catalog = fakeCatalog();
  return { file: writeCatalog(catalog), catalog, env: { LLM_HUB_TODAY: TODAY } };
}

/** Ids to try, picked by lifecycle status: two in service from different providers when there are any. */
export function sampleIds(catalog) {
  const usable = catalog.models.filter((model) => ["active", "preview"].includes(model.status) && !model.archived);
  const first = usable[0];
  const other = usable.find((model) => model.provider !== first.provider);
  const byStatus = (status) => catalog.models.find((model) => model.status === status)?.id;
  return { first: first.id, other: other?.id, deprecated: byStatus("deprecated"), retired: byStatus("retired") };
}
