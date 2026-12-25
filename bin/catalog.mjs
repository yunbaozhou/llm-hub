// Where the catalog comes from: a local file, or an https URL cached for a day.
import { createHash } from "node:crypto";
import { mkdir, readFile, rename, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const DEFAULT_CATALOG = "https://yunbaozhou.github.io/llm-hub/api/catalog.json";
export const MAX_AGE_MS = 24 * 60 * 60 * 1000;
const TIMEOUT_MS = 20_000;
const MAX_REDIRECTS = 5;
const CALLABLE = ["active", "preview", "legacy", "deprecated"];

export class CatalogError extends Error {}

export function cacheDirectory(env = process.env, platform = process.platform) {
  if (env.LLM_HUB_CACHE_DIR) return env.LLM_HUB_CACHE_DIR;
  if (platform === "win32") {
    return path.join(env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local"), "llm-hub", "Cache");
  }
  if (platform === "darwin") return path.join(os.homedir(), "Library", "Caches", "llm-hub");
  return path.join(env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "llm-hub");
}

/** Today's date (UTC, like the catalog's own). LLM_HUB_TODAY pins it for reproducible runs. */
export function currentDate(env = process.env) {
  const pinned = env.LLM_HUB_TODAY;
  if (!pinned) return new Date().toISOString().slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(pinned)) throw new CatalogError("LLM_HUB_TODAY must look like 2027-01-31.");
  return pinned;
}

/**
 * Bring a catalog up to `today`. A cached or hand-fed copy can be older than the
 * dates it carries, so the catalog's own lifecycle rule (effective_status in
 * llm_hub/catalog/lifecycle.py) is applied again: a retirement date that has
 * passed means retired, a deprecation date that has passed means deprecated.
 */
export function asOf(catalog, today) {
  const models = catalog.models.map((model) => {
    if (model.status === "retired") return model;
    if (model.retires && model.retires <= today) return { ...model, status: "retired", archived: true };
    if (model.deprecated && model.deprecated <= today && CALLABLE.includes(model.status)) {
      return { ...model, status: "deprecated" };
    }
    return model;
  });
  return { ...catalog, today, models };
}

/**
 * Load the catalog from `source` (https URL or local path; the public catalog when empty).
 * Returns { catalog, source, origin } where origin is "file", "network", "cache" or "stale-cache".
 */
export async function loadCatalog(source, options = {}) {
  const {
    fetchImpl = globalThis.fetch,
    cacheDir = cacheDirectory(),
    now = Date.now,
    warn = (message) => process.stderr.write(`${message}\n`),
  } = options;
  const location = source || DEFAULT_CATALOG;
  const scheme = /^([a-z][a-z0-9+.-]*):\/\//i.exec(location)?.[1].toLowerCase();
  if (!scheme || scheme === "file") {
    const file = scheme ? fileURLToPath(location) : location;
    let text;
    try {
      text = await readFile(file, "utf8");
    } catch (error) {
      throw new CatalogError(`Could not read the catalog file ${file}: ${error.message}`);
    }
    return { catalog: parse(text, file), source: file, origin: "file" };
  }
  if (scheme !== "https") {
    throw new CatalogError(`A catalog must be an https: URL or a local file, not ${scheme}: (${location}).`);
  }

  const key = createHash("sha256").update(location).digest("hex").slice(0, 16);
  const file = path.join(cacheDir, `catalog-${key}.json`);
  const cached = await readCache(file);
  if (cached && now() - cached.savedAt < MAX_AGE_MS) {
    return { catalog: cached.catalog, source: location, origin: "cache" };
  }
  try {
    const text = await download(location, fetchImpl);
    const catalog = parse(text, location);
    // A read-only cache directory only costs the next run a download.
    await saveCache(file, text).catch(() => {});
    return { catalog, source: location, origin: "network" };
  } catch (error) {
    const reason = error.cause?.code || error.cause?.message || error.message;
    if (!cached) throw new CatalogError(`Could not download the catalog from ${location}: ${reason}`);
    const saved = new Date(cached.savedAt).toISOString().slice(0, 16).replace("T", " ");
    warn(`llm-hub: could not refresh the catalog (${reason}); using the copy cached on ${saved} UTC.`);
    return { catalog: cached.catalog, source: location, origin: "stale-cache" };
  }
}

function parse(text, where) {
  let document;
  try {
    document = JSON.parse(text);
  } catch {
    throw new CatalogError(`${where} is not JSON.`);
  }
  if (!document || !Array.isArray(document.models)) {
    throw new CatalogError(`${where} is not an LLM Hub catalog: it has no "models" list.`);
  }
  return document;
}

async function readCache(file) {
  try {
    const [text, info] = await Promise.all([readFile(file, "utf8"), stat(file)]);
    return { catalog: parse(text, file), savedAt: info.mtimeMs };
  } catch {
    return null;
  }
}

async function saveCache(file, text) {
  await mkdir(path.dirname(file), { recursive: true });
  const partial = `${file}.${process.pid}.tmp`;
  await writeFile(partial, text);
  await rename(partial, file);
}

// Redirects are followed by hand so that every hop stays on https.
async function download(url, fetchImpl) {
  let target = url;
  for (let hop = 0; hop <= MAX_REDIRECTS; hop += 1) {
    const response = await fetchImpl(target, {
      redirect: "manual",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const next = response.status >= 300 && response.status < 400 && response.headers.get("location");
    if (!next) {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.text();
    }
    target = new URL(next, target).href;
    if (!target.startsWith("https:")) throw new Error(`redirected to a non-https address (${target})`);
  }
  throw new Error("too many redirects");
}
