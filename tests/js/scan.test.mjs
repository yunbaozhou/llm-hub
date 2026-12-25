import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";

import { asOf } from "../../bin/catalog.mjs";
import { failing, githubAnnotations, lifecycleIndex, scanPaths, scanText } from "../../bin/scan.mjs";
import { daysFrom, fakeCatalog, fakeModel, run, tempDir, TODAY, writeCatalog, writeTree } from "./helpers.mjs";

const catalog = asOf(fakeCatalog(), TODAY);
const index = lifecycleIndex(catalog);
const ids = (text, using = index) => scanText(text, using).map((hit) => hit.id);

test("an id counts only as a whole token", () => {
  const matches = [
    '"gpt-4.1"',
    "'gpt-4.1'",
    "`gpt-4.1`",
    "model=gpt-4.1,",
    "model: gpt-4.1",
    "We still call gpt-4.1.",
    "We still call gpt-4.1",
    "gpt-4.1 is what we call",
    "(gpt-4.1)",
    "[gpt-4.1]",
    "use gpt-4.1; then stop",
    "provider/gpt-4.1",
    "gpt-4.1:beta",
    "gpt-4.1\tnext",
    "还在用gpt-4.1模型",
    "ends a line with gpt-4.1.\nNext line",
    "a .gpt-4.1 after a stray dot",
  ];
  for (const text of matches) assert.deepEqual(ids(text), ["gpt-4.1"], text);

  const misses = [
    "gpt-4.1-mini",
    "my-gpt-4.1x",
    "my-gpt-4.1",
    "xgpt-4.1",
    "_gpt-4.1",
    "gpt-4.1x",
    "gpt-4.10",
    "gpt-4.1_beta",
    "gpt-4.1.5",
    "gpt-4.1.json",
    "vendor.gpt-4.1",
    "GPT-4.1",
  ];
  for (const text of misses) assert.deepEqual(ids(text), [], text);
});

test("a short id is not found inside a longer version of the same name", () => {
  const short = lifecycleIndex(
    asOf(fakeCatalog(TODAY, [fakeModel("gpt-4", { status: "retired", archived: true })]), TODAY)
  );
  assert.deepEqual(ids('"gpt-4" gpt-4, gpt-4. gpt-4', short), ["gpt-4", "gpt-4", "gpt-4", "gpt-4"]);
  assert.deepEqual(ids("gpt-4o gpt-4-turbo gpt-4.5 gpt-40 gpt-4_x", short), []);
  assert.deepEqual(ids("gpt-4.1", short), ["gpt-4.1"]);
});

test("positions are one-based lines and columns", () => {
  const text = 'first line\r\n  model = "gpt-4.1"\n\nlast gpt-4.1 and old-model-20240101';
  assert.deepEqual(scanText(text, index), [
    { id: "gpt-4.1", line: 2, column: 12 },
    { id: "gpt-4.1", line: 4, column: 6 },
    { id: "old-model-20240101", line: 4, column: 18 },
  ]);
  assert.deepEqual(scanText("gpt-4.1", index), [{ id: "gpt-4.1", line: 1, column: 1 }]);
  assert.deepEqual(scanText("", index), []);
});

test("the longest id at a position wins", () => {
  const both = lifecycleIndex(
    asOf(
      fakeCatalog(TODAY, [
        fakeModel("gpt-4.1-mini", { status: "retired", archived: true, retires: daysFrom(TODAY, -3) }),
      ]),
      TODAY
    )
  );
  assert.deepEqual(ids('"gpt-4.1-mini"', both), ["gpt-4.1-mini"]);
  assert.deepEqual(ids("gpt-4.1 then gpt-4.1-mini", both), ["gpt-4.1", "gpt-4.1-mini"]);
  assert.deepEqual(ids("gpt-4.1-minimal", both), []);
  // An id that contains a separator falls back to the shorter id when it is not whole.
  const nested = lifecycleIndex(
    asOf(fakeCatalog(TODAY, [fakeModel("gpt-4.1:free", { status: "retired", archived: true })]), TODAY)
  );
  assert.deepEqual(ids("gpt-4.1:free", nested), ["gpt-4.1:free"]);
  assert.deepEqual(ids("gpt-4.1:freedom", nested), ["gpt-4.1"]);
});

test("only deprecated and retired models are looked for", () => {
  assert.deepEqual(ids('"acme-large" "zeta-pro" "acme-small"'), []);
  assert.deepEqual(ids('"drifter-1"'), ["drifter-1"]);
  const none = lifecycleIndex({ today: TODAY, models: catalog.models.filter((model) => model.status === "active") });
  assert.equal(none.pattern, null);
  assert.deepEqual(scanText('"gpt-4.1"', none), []);
});

test("an undated alias counts when the engine resolves it to a model that is leaving", () => {
  assert.deepEqual(ids('"old-model"'), ["old-model"]);
  assert.equal(index.ids.get("old-model").status, "retired");
  // A newer snapshot in service owns the alias, so only the dated id is flagged.
  const renewed = lifecycleIndex(asOf(fakeCatalog(TODAY, [fakeModel("old-model-20300101")]), TODAY));
  assert.deepEqual(ids('"old-model" and "old-model-20240101"', renewed), ["old-model-20240101"]);
});

test("an id shared with a model in service is not flagged", () => {
  const shared = lifecycleIndex(
    asOf(fakeCatalog(TODAY, [fakeModel("successor", { ids: ["successor", "gpt-4.1"] })]), TODAY)
  );
  assert.deepEqual(ids('"gpt-4.1"', shared), []);
});

test("ids that could be ordinary words need model-like surroundings", () => {
  for (const text of ['"q7"', "'q7'", "model: q7", "MODEL=q7", "--model q7", '"vendor/q7"', "models = [a, q7]"]) {
    assert.deepEqual(ids(text), ["q7"], text);
  }
  for (const text of ["q7 = load()", "we tried q7 once", "return q7;", "x/q7/y", '"some words q7"']) {
    assert.deepEqual(ids(text), [], text);
  }
});

test("a line marked llm-hub-ignore is left alone", () => {
  assert.deepEqual(ids('LEGACY = "gpt-4.1"  # llm-hub-ignore\nLIVE = "gpt-4.1"'), ["gpt-4.1"]);
  assert.equal(scanText('LEGACY = "gpt-4.1"  # llm-hub-ignore\nLIVE = "gpt-4.1"', index)[0].line, 2);
});

test("findings carry status, dates, days left and the provider's replacement", () => {
  const directory = writeTree(tempDir(), { "app.py": 'A = "gpt-4.1"\nB = "old-model-20240101"\nC = "drifter-1"\n' });
  const { findings, files } = scanPaths([directory], catalog, { base: directory });
  assert.equal(files, 1);
  assert.deepEqual(findings, [
    {
      file: "app.py",
      line: 1,
      column: 6,
      id: "gpt-4.1",
      model: "GPT-4.1",
      provider: "Legacyco",
      status: "deprecated",
      deprecated: daysFrom(TODAY, -60),
      retires: daysFrom(TODAY, 30),
      days_left: 30,
      replaced_by: "acme-small",
    },
    {
      file: "app.py",
      line: 2,
      column: 6,
      id: "old-model-20240101",
      model: "OLD-MODEL-20240101",
      provider: "Legacyco",
      status: "retired",
      deprecated: daysFrom(TODAY, -400),
      retires: daysFrom(TODAY, -100),
      days_left: -100,
      replaced_by: "zeta-pro",
    },
    {
      file: "app.py",
      line: 3,
      column: 6,
      id: "drifter-1",
      model: "DRIFTER-1",
      provider: "Legacyco",
      status: "deprecated",
      deprecated: daysFrom(TODAY, -5),
      retires: null,
      days_left: null,
      replaced_by: null,
    },
  ]);
});

test("the walk skips dependencies, build output, virtualenvs, lock files, binaries and large files", () => {
  const hit = 'model = "gpt-4.1"\n';
  const directory = writeTree(tempDir(), {
    "src/app.py": hit,
    "docs/notes.md": hit,
    ".github/workflows/ci.yml": hit,
    ".git/config": hit,
    "node_modules/pkg/index.js": hit,
    "sub/node_modules/pkg/index.js": hit,
    "dist/bundle.js": hit,
    "build/out.js": hit,
    ".venv/lib/site.py": hit,
    "venv/lib/site.py": hit,
    "tools/py311/pyvenv.cfg": "home = /usr/bin\n",
    "tools/py311/lib/site.py": hit,
    "package-lock.json": hit,
    "yarn.lock": hit,
    "pnpm-lock.yaml": hit,
    "uv.lock": hit,
    "go.sum": hit,
    "web/app.min.js": hit,
    "web/app.js.map": hit,
    "logo.png": hit,
    "blob.dat": Buffer.concat([Buffer.from([0, 1, 2]), Buffer.from(hit)]),
    "big.txt": hit + "x".repeat(1024 * 1024),
    "unlock.js": hit,
  });
  const { findings, files } = scanPaths([directory], catalog, { base: directory });
  assert.deepEqual(
    findings.map((finding) => finding.file),
    [".github/workflows/ci.yml", "docs/notes.md", "src/app.py", "unlock.js"]
  );
  assert.equal(files, 4);

  // A file named on the command line is read even if a directory walk would pass it by,
  // and a file reached through two paths is read once.
  const named = scanPaths([path.join(directory, "uv.lock"), path.join(directory, "src"), directory], catalog, {
    base: directory,
  });
  assert.deepEqual(
    named.findings.map((finding) => finding.file),
    [".github/workflows/ci.yml", "docs/notes.md", "src/app.py", "unlock.js", "uv.lock"]
  );
  assert.throws(() => scanPaths([path.join(directory, "missing")], catalog), /No such file or directory/);
});

test("paths are shown relative to the working directory, or as given when outside it", () => {
  const directory = writeTree(tempDir(), { "inside/app.py": 'm = "gpt-4.1"\n', "elsewhere/app.py": 'm = "gpt-4.1"\n' });
  const base = path.join(directory, "inside");
  const outside = path.join(directory, "elsewhere", "app.py");
  const { findings } = scanPaths([base, outside], catalog, { base });
  assert.deepEqual(
    findings.map((finding) => finding.file).sort(),
    [outside.split(path.sep).join("/"), "app.py"].sort()
  );
});

test("fail-on and fail-within-days decide which findings fail", () => {
  const deprecated = { status: "deprecated", days_left: 30 };
  const undated = { status: "deprecated", days_left: null };
  const retired = { status: "retired", days_left: -5 };
  assert.deepEqual(failing([deprecated, undated, retired]), [retired]);
  assert.deepEqual(failing([deprecated, undated], { failOn: "retired" }), []);
  assert.deepEqual(failing([deprecated, undated], { failOn: "deprecated" }), [deprecated, undated]);
  assert.deepEqual(failing([deprecated, undated], { failWithinDays: 30 }), [deprecated]);
  assert.deepEqual(failing([deprecated, undated], { failWithinDays: 29 }), []);
});

test("GitHub annotations escape what would break the command", () => {
  const [line] = githubAnnotations(
    [
      {
        file: "a,b:c%.py",
        line: 3,
        column: 7,
        id: "q7",
        model: "Q7",
        provider: "P",
        status: "retired",
        retires: null,
        days_left: null,
        replaced_by: null,
      },
    ],
    catalog
  );
  assert.match(line, /^::error file=a%2Cb%3Ac%25\.py,line=3,col=7::q7 \(Q7, P\): en:retired /);
  assert.ok(!line.includes("\n"));
});

// --- the command -------------------------------------------------------------

const catalogFile = writeCatalog(fakeCatalog());
const scan = (cwd, ...args) => run(["scan", ...args, "--catalog", catalogFile], { cwd, env: { LLM_HUB_TODAY: TODAY } });

test("scan exits 0 on a clean tree and says so in one line", () => {
  const directory = writeTree(tempDir(), { "app.py": 'model = "acme-large"\n', "notes.md": "nothing here\n" });
  const done = scan(directory);
  assert.equal(done.code, 0);
  assert.equal(done.stdout, "llm-hub scan: no deprecated or retired model ids in 2 files.\n");
});

test("scan exit codes follow --fail-on and --fail-within-days", () => {
  const leaving = writeTree(tempDir(), { "app.py": 'model = "gpt-4.1"\n' });
  assert.equal(scan(leaving).code, 0, "deprecated does not fail by default");
  assert.equal(scan(leaving, "--fail-on", "retired").code, 0);
  assert.equal(scan(leaving, "--fail-on", "deprecated").code, 1);
  assert.equal(scan(leaving, "--fail-within-days", "30").code, 1);
  assert.equal(scan(leaving, "--fail-within-days=29").code, 0);

  const gone = writeTree(tempDir(), { "config/models.yaml": "model: old-model-20240101\n" });
  assert.equal(scan(gone).code, 1, "retired fails by default");
  assert.equal(scan(gone, "config").code, 1);
  assert.equal(scan(gone, "config/models.yaml").code, 1);

  const undated = writeTree(tempDir(), { "app.py": 'model = "drifter-1"\n' });
  assert.equal(scan(undated, "--fail-within-days", "9999").code, 0, "no date means no deadline");
});

test("scan reports usage mistakes with exit code 2", () => {
  const directory = writeTree(tempDir(), { "app.py": "" });
  for (const args of [
    ["--fail-on", "sometime"],
    ["--fail-within-days", "soon"],
    ["--json", "--github"],
    ["missing-directory"],
    ["--nope"],
  ]) {
    const done = scan(directory, ...args);
    assert.equal(done.code, 2, args.join(" "));
    assert.match(done.stderr, /^llm-hub: /);
    assert.equal(done.stdout, "");
  }
});

test("scan prints file, line, column, status, dates and the replacement as text", () => {
  const directory = writeTree(tempDir(), {
    "src/app.py": 'A = "acme-large"\nB = "gpt-4.1"\n',
    "old.cfg": "model=old-model-20240101\n",
  });
  const done = scan(directory);
  const lines = done.stdout.trimEnd().split("\n");
  assert.deepEqual(lines, [
    `old.cfg:1:7  old-model-20240101 (OLD-MODEL-20240101, Legacyco): en:retired Retired ${daysFrom(TODAY, -100)} (100 days ago). Provider's replacement: zeta-pro.`,
    `src/app.py:2:6  gpt-4.1 (GPT-4.1, Legacyco): en:deprecated Retires ${daysFrom(TODAY, 30)} (30 days left). Provider's replacement: acme-small.`,
    "llm-hub scan: 1 retired and 1 deprecated model id references in 2 of 2 files (failing).",
  ]);
  assert.equal(done.code, 1);

  const chinese = scan(directory, "--lang", "zh").stdout;
  assert.match(chinese, /zh:retired/);
  assert.match(chinese, /官方替代：zeta-pro。/);
});

test("scan --github prints an error for retired and a warning for deprecated", () => {
  const directory = writeTree(tempDir(), { "src/app.py": 'A = "gpt-4.1"\n  B = "old-model"\nC = "drifter-1"\n' });
  const done = scan(directory, "--github");
  const lines = done.stdout.trimEnd().split("\n");
  assert.equal(lines.length, 4);
  assert.match(lines[0], /^::warning file=src\/app\.py,line=1,col=6::gpt-4\.1 .*30 days left.*acme-small/);
  assert.match(lines[1], /^::error file=src\/app\.py,line=2,col=8::old-model .*en:retired.*zeta-pro/);
  assert.match(
    lines[2],
    /^::warning file=src\/app\.py,line=3,col=6::drifter-1 .*No retirement date announced.*llm-hub check drifter-1/
  );
  assert.match(lines[3], /^llm-hub scan: 1 retired and 2 deprecated/);
  assert.equal(done.code, 1);
});

test("scan --json prints the findings as JSON and the summary on stderr", () => {
  const directory = writeTree(tempDir(), { "app.py": 'A = "gpt-4.1"\n' });
  const done = scan(directory, "--json", "--fail-on", "deprecated");
  const report = JSON.parse(done.stdout);
  assert.equal(report.today, TODAY);
  assert.equal(report.files_scanned, 1);
  assert.equal(report.failed, true);
  assert.equal(report.findings.length, 1);
  assert.deepEqual(
    { ...report.findings[0] },
    {
      file: "app.py",
      line: 1,
      column: 6,
      id: "gpt-4.1",
      model: "GPT-4.1",
      provider: "Legacyco",
      status: "deprecated",
      deprecated: daysFrom(TODAY, -60),
      retires: daysFrom(TODAY, 30),
      days_left: 30,
      replaced_by: "acme-small",
    }
  );
  assert.match(
    done.stderr,
    /^llm-hub scan: 0 retired and 1 deprecated model id reference in 1 of 1 file \(failing\)\.\n$/
  );
  assert.equal(done.code, 1);
});

test("a retirement date that has passed counts as retired even if the catalog copy is older", () => {
  const directory = writeTree(tempDir(), { "app.py": 'A = "gpt-4.1"\n' });
  const later = daysFrom(TODAY, 30);
  const done = run(["scan", "--json", "--catalog", catalogFile], { cwd: directory, env: { LLM_HUB_TODAY: later } });
  const [finding] = JSON.parse(done.stdout).findings;
  assert.equal(finding.status, "retired");
  assert.equal(finding.days_left, 0);
  assert.equal(done.code, 1);
});

test("one very long line with thousands of ids does not blow up", () => {
  const many = 'x="gpt-4.1";'.repeat(60000);
  for (const text of [many, `${many} // llm-hub-ignore\n${many}`]) {
    const started = performance.now();
    const hits = scanText(text, index);
    assert.equal(hits.length, 60000);
    assert.equal(hits.at(-1).column, many.length - 8);
    assert.ok(performance.now() - started < 5000);
  }
});

test("scanning stays quick on a tree of many files", () => {
  const files = {};
  for (let number = 0; number < 2000; number += 1) {
    files[`pkg${number % 40}/module${number}.py`] = `# module ${number}\n${"value = compute(1, 2, 3)\n".repeat(200)}`;
  }
  files["pkg7/needle.py"] = 'model = "gpt-4.1"\n';
  const directory = writeTree(tempDir(), files);
  const started = performance.now();
  const { findings, files: count } = scanPaths([directory], catalog, { base: directory });
  const elapsed = performance.now() - started;
  assert.equal(count, 2001);
  assert.deepEqual(
    findings.map((finding) => finding.file),
    ["pkg7/needle.py"]
  );
  // About 10 MB of source; this takes a fraction of a second, the bound only catches a blow-up.
  assert.ok(elapsed < 10000, `took ${Math.round(elapsed)} ms`);
});
