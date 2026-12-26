import assert from "node:assert/strict";
import { readdirSync, utimesSync, writeFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

import {
  AccessError,
  asOf,
  cacheDirectory,
  CatalogError,
  catalogSource,
  credentials,
  DEFAULT_CATALOG,
  currentDate,
  loadCatalog,
  MAX_AGE_MS,
} from "../../bin/catalog.mjs";
import { daysFrom, fakeCatalog, fakeModel, run, tempDir, TODAY, writeCatalog } from "./helpers.mjs";

const URL_A = "https://catalog.example.test/api/catalog.json";
const body = JSON.stringify(fakeCatalog());

/** A stand-in for fetch that answers from a list of responses and records what was asked. */
function fakeFetch(...responses) {
  const calls = [];
  const fetchImpl = async (url) => {
    calls.push(url);
    const next = responses.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  return { fetchImpl, calls };
}
const ok = (text = body) => new Response(text, { status: 200 });
const redirect = (location) => new Response(null, { status: 302, headers: { location } });

function ageCache(cacheDir, milliseconds) {
  const [name] = readdirSync(cacheDir);
  const then = new Date(Date.now() - milliseconds);
  utimesSync(path.join(cacheDir, name), then, then);
}

test("a local path or file: URL is read directly", async () => {
  const file = writeCatalog(fakeCatalog());
  const fromPath = await loadCatalog(file);
  assert.equal(fromPath.origin, "file");
  assert.equal(fromPath.catalog.models.length, fakeCatalog().models.length);
  assert.equal((await loadCatalog(pathToFileURL(file).href)).origin, "file");
});

test("a missing or malformed catalog file is a clear error", async () => {
  const directory = tempDir();
  await assert.rejects(loadCatalog(path.join(directory, "none.json")), CatalogError);
  writeFileSync(path.join(directory, "broken.json"), "{ not json");
  await assert.rejects(loadCatalog(path.join(directory, "broken.json")), /is not JSON/);
  writeFileSync(path.join(directory, "other.json"), '{"hello": "world"}');
  await assert.rejects(loadCatalog(path.join(directory, "other.json")), /no "models" list/);
});

test("only https URLs are fetched", async () => {
  const { fetchImpl, calls } = fakeFetch(ok());
  for (const source of ["http://catalog.example.test/catalog.json", "ftp://catalog.example.test/catalog.json"]) {
    await assert.rejects(loadCatalog(source, { fetchImpl, cacheDir: tempDir() }), /https: URL or a local file/);
  }
  assert.deepEqual(calls, []);
});

test("a download is cached and reused for 24 hours", async () => {
  const cacheDir = path.join(tempDir(), "nested", "cache");
  const { fetchImpl, calls } = fakeFetch(ok(), ok());
  const first = await loadCatalog(URL_A, { fetchImpl, cacheDir });
  assert.equal(first.origin, "network");
  assert.equal(readdirSync(cacheDir).length, 1);

  const second = await loadCatalog(URL_A, { fetchImpl, cacheDir });
  assert.equal(second.origin, "cache");
  assert.deepEqual(second.catalog, first.catalog);
  assert.deepEqual(calls, [URL_A]);

  ageCache(cacheDir, MAX_AGE_MS + 60_000);
  assert.equal((await loadCatalog(URL_A, { fetchImpl, cacheDir })).origin, "network");
  assert.equal(calls.length, 2);
  // The refreshed copy is fresh again.
  assert.equal((await loadCatalog(URL_A, { fetchImpl, cacheDir })).origin, "cache");
});

test("each URL has its own cached copy", async () => {
  const cacheDir = tempDir();
  const other = JSON.stringify({ ...fakeCatalog(), models: [] });
  const { fetchImpl } = fakeFetch(ok(), ok(other));
  await loadCatalog(URL_A, { fetchImpl, cacheDir });
  const second = await loadCatalog("https://other.example.test/api/catalog.json", { fetchImpl, cacheDir });
  assert.equal(second.origin, "network");
  assert.equal(second.catalog.models.length, 0);
  assert.equal(readdirSync(cacheDir).length, 2);
});

test("when the download fails an older cached copy is used, and stderr says so", async () => {
  const cacheDir = tempDir();
  await loadCatalog(URL_A, { ...fakeFetch(ok()), cacheDir });
  ageCache(cacheDir, MAX_AGE_MS * 3);

  for (const failure of [
    new Error("network down"),
    new Response("nope", { status: 503 }),
    ok("<html>not a catalog</html>"),
  ]) {
    const warnings = [];
    const loaded = await loadCatalog(URL_A, {
      ...fakeFetch(failure),
      cacheDir,
      warn: (message) => warnings.push(message),
    });
    assert.equal(loaded.origin, "stale-cache");
    assert.equal(loaded.catalog.models.length, fakeCatalog().models.length);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /could not refresh the catalog .*using the copy cached on \d{4}-\d{2}-\d{2}/);
  }
});

test("when the download fails and nothing is cached the error names the URL", async () => {
  const warnings = [];
  const options = {
    ...fakeFetch(new Error("network down")),
    cacheDir: tempDir(),
    warn: (message) => warnings.push(message),
  };
  await assert.rejects(loadCatalog(URL_A, options), (error) => {
    assert.ok(error instanceof CatalogError);
    assert.match(error.message, /Could not download the catalog from https:\/\/catalog\.example\.test.*network down/);
    return true;
  });
  assert.deepEqual(warnings, []);
});

test("redirects are followed only while they stay on https", async () => {
  const moved = "https://cdn.example.test/catalog.json";
  const followed = fakeFetch(redirect(moved), ok());
  assert.equal((await loadCatalog(URL_A, { fetchImpl: followed.fetchImpl, cacheDir: tempDir() })).origin, "network");
  assert.deepEqual(followed.calls, [URL_A, moved]);

  const downgraded = fakeFetch(redirect("http://cdn.example.test/catalog.json"), ok());
  await assert.rejects(loadCatalog(URL_A, { fetchImpl: downgraded.fetchImpl, cacheDir: tempDir() }), /non-https/);
  assert.deepEqual(downgraded.calls, [URL_A]);
});

test("a cache directory that cannot be written does not stop a run", async () => {
  const blocker = path.join(tempDir(), "a-file");
  writeFileSync(blocker, "");
  const loaded = await loadCatalog(URL_A, { ...fakeFetch(ok()), cacheDir: path.join(blocker, "cache") });
  assert.equal(loaded.origin, "network");
});

test("the cache lives in the user's cache directory", () => {
  assert.equal(cacheDirectory({ LLM_HUB_CACHE_DIR: "/elsewhere" }, "linux"), "/elsewhere");
  assert.equal(cacheDirectory({ XDG_CACHE_HOME: "/xdg" }, "linux"), path.join("/xdg", "llm-hub"));
  assert.match(cacheDirectory({}, "linux"), /\.cache[\\/]llm-hub$/);
  assert.match(cacheDirectory({}, "darwin"), /Library[\\/]Caches[\\/]llm-hub$/);
  assert.equal(cacheDirectory({ LOCALAPPDATA: "/local" }, "win32"), path.join("/local", "llm-hub", "Cache"));
});

test("today is the current UTC date unless pinned", () => {
  assert.equal(currentDate({}), new Date().toISOString().slice(0, 10));
  assert.equal(currentDate({ LLM_HUB_TODAY: "2031-02-03" }), "2031-02-03");
  assert.throws(() => currentDate({ LLM_HUB_TODAY: "tomorrow" }), CatalogError);
});

test("asOf applies dates that have passed since the catalog was built", () => {
  const original = fakeCatalog(TODAY, [
    fakeModel("announced", { deprecated: daysFrom(TODAY, 10), retires: daysFrom(TODAY, 40) }),
    fakeModel("gone-early", { status: "retired", archived: true, retires: daysFrom(TODAY, 90) }),
  ]);
  const status = (catalog, id) => catalog.models.find((model) => model.id === id).status;

  const same = asOf(original, TODAY);
  assert.equal(same.today, TODAY);
  assert.deepEqual(same.models, original.models);

  const later = asOf(original, daysFrom(TODAY, 10));
  assert.equal(status(later, "announced"), "deprecated");
  assert.equal(status(later, "gpt-4.1"), "deprecated");
  assert.equal(status(later, "acme-large"), "active");

  const muchLater = asOf(original, daysFrom(TODAY, 40));
  assert.equal(status(muchLater, "announced"), "retired");
  assert.equal(status(muchLater, "gpt-4.1"), "retired");
  assert.equal(muchLater.models.find((model) => model.id === "gpt-4.1").archived, true);
  assert.equal(status(muchLater, "gone-early"), "retired");
  // The catalog passed in is left as it was.
  assert.equal(status(original, "announced"), "active");
  assert.equal(original.today, TODAY);
});

// --- through the command -------------------------------------------------------

test("--catalog wins over LLM_HUB_CATALOG, and both accept a local file", () => {
  const real = writeCatalog(fakeCatalog());
  const empty = writeCatalog({ ...fakeCatalog(), models: [] });
  const env = { LLM_HUB_TODAY: TODAY };
  const fromEnv = run(["check", "gpt-4.1", "--json"], { env: { ...env, LLM_HUB_CATALOG: real } });
  assert.equal(JSON.parse(fromEnv.stdout).verdict, "deprecated");
  const fromFlag = run(["check", "gpt-4.1", "--json", "--catalog", empty], { env: { ...env, LLM_HUB_CATALOG: real } });
  assert.equal(JSON.parse(fromFlag.stdout).verdict, "unknown");
});

test("a catalog that cannot be used ends the run with exit code 2", () => {
  for (const source of ["http://catalog.example.test/catalog.json", path.join(tempDir(), "missing.json")]) {
    const done = run(["check", "gpt-4.1", "--catalog", source]);
    assert.equal(done.code, 2, source);
    assert.match(done.stderr, /^llm-hub: /);
    assert.equal(done.stdout, "");
  }
});

test("the command falls back to its cached copy when the URL cannot be reached", async () => {
  // Nothing listens on port 9 of this machine, so the download fails at once.
  const unreachable = "https://127.0.0.1:9/api/catalog.json";
  const cacheDir = tempDir();
  await loadCatalog(unreachable, { ...fakeFetch(ok()), cacheDir });
  ageCache(cacheDir, MAX_AGE_MS * 2);
  const env = { LLM_HUB_TODAY: TODAY, LLM_HUB_CACHE_DIR: cacheDir };
  const done = run(["check", "gpt-4.1", "--json", "--catalog", unreachable], { env });
  assert.equal(done.code, 0, done.stderr);
  assert.equal(JSON.parse(done.stdout).verdict, "deprecated");
  assert.match(done.stderr, /could not refresh the catalog .*using the copy cached on/);

  const nothingCached = run(["check", "gpt-4.1", "--catalog", unreachable], {
    env: { ...env, LLM_HUB_CACHE_DIR: tempDir() },
  });
  assert.equal(nothingCached.code, 2);
  assert.match(nothingCached.stderr, /Could not download the catalog from https:\/\/127\.0\.0\.1:9/);
});

/* ---- A service that asks for a subscription key ---------------------------------- */
const SERVICE = "https://hub.example.test";
const auth = { key: "llmhub_secret", origin: SERVICE };

/** A stand-in for fetch that also records the headers each request carried. */
function recordingFetch(...responses) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, key: init.headers["x-api-key"] });
    return responses.shift();
  };
  return { fetchImpl, calls };
}

test("the catalog comes from the flag, then the environment, then the subscription service", () => {
  assert.equal(catalogSource("./mine.json", { LLM_HUB_API_URL: SERVICE }), "./mine.json");
  assert.equal(catalogSource(undefined, { LLM_HUB_CATALOG: URL_A, LLM_HUB_API_URL: SERVICE }), URL_A);
  assert.equal(catalogSource(undefined, { LLM_HUB_API_URL: `${SERVICE}/` }), `${SERVICE}/v1/catalog`);
  assert.equal(catalogSource(undefined, {}), DEFAULT_CATALOG);
});

test("a key needs the address of the service it belongs to", () => {
  assert.equal(credentials({ LLM_HUB_API_KEY: "k" }), null);
  assert.deepEqual(credentials({ LLM_HUB_API_KEY: "k", LLM_HUB_API_URL: `${SERVICE}/v1` }), { key: "k", origin: SERVICE });
  assert.throws(() => credentials({ LLM_HUB_API_KEY: "k", LLM_HUB_API_URL: "hub" }), CatalogError);
});

test("the subscription key is sent to its own service and nowhere else", async () => {
  const own = recordingFetch(ok());
  await loadCatalog(`${SERVICE}/v1/catalog`, { ...own, cacheDir: tempDir(), auth });
  assert.deepEqual(own.calls, [{ url: `${SERVICE}/v1/catalog`, key: "llmhub_secret" }]);

  const other = recordingFetch(ok());
  await loadCatalog(URL_A, { ...other, cacheDir: tempDir(), auth });
  assert.equal(other.calls[0].key, undefined);

  // A redirect to another host does not carry the key along.
  const moved = recordingFetch(redirect("https://elsewhere.example.test/catalog.json"), ok());
  await loadCatalog(`${SERVICE}/v1/catalog`, { ...moved, cacheDir: tempDir(), auth });
  assert.deepEqual(moved.calls.map((call) => call.key), ["llmhub_secret", undefined]);
});

test("a refused key is reported, and an older cached copy is not used in its place", async () => {
  const cacheDir = tempDir();
  const source = `${SERVICE}/v1/catalog`;
  await loadCatalog(source, { ...recordingFetch(ok()), cacheDir, auth });
  ageCache(cacheDir, MAX_AGE_MS * 3);

  const refused = (status) => loadCatalog(source, { ...recordingFetch(new Response("{}", { status })), cacheDir, auth });
  await assert.rejects(refused(401), (error) => error instanceof AccessError && /did not accept the key/.test(error.message));
  await assert.rejects(refused(402), (error) => error instanceof AccessError && /ended or was cancelled.*\/pricing/.test(error.message));
  const missing = loadCatalog(source, { ...recordingFetch(new Response("{}", { status: 401 })), cacheDir, auth: null });
  await assert.rejects(missing, /needs a subscription key\. Set LLM_HUB_API_URL/);
});

test("plain http is read from this machine only", async () => {
  const local = await loadCatalog("http://127.0.0.1:8000/v1/catalog", { ...recordingFetch(ok()), cacheDir: tempDir(), auth: null });
  assert.equal(local.origin, "network");
  await assert.rejects(loadCatalog("http://hub.example.test/v1/catalog", { ...recordingFetch(ok()), cacheDir: tempDir() }), /must be an https: URL/);
});

