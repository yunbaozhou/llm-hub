// Find model ids in a codebase that their provider has deprecated or retired.
import { closeSync, fstatSync, openSync, readdirSync, readSync, statSync } from "node:fs";
import path from "node:path";

import { engine } from "./engine.mjs";
import { vocabulary } from "./localize.mjs";
import { MESSAGES } from "./messages.mjs";

const MAX_FILE_BYTES = 1024 * 1024;
const SKIPPED_DIRECTORIES = new Set([
  ".git",
  ".hg",
  ".svn",
  "node_modules",
  "dist",
  "build",
  ".venv",
  "venv",
  "__pycache__",
  ".tox",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
]);
const LOCK_FILE = /(?:[.-]lock(?:b|\.json|\.ya?ml)?|^go\.sum|^npm-shrinkwrap\.json)$/;
const GENERATED_FILE = /\.(?:min\.(?:js|css)|map)$/;
const BINARY_EXTENSIONS = new Set(
  (
    "7z a avi bin bmp bz2 class db dll dmg dylib eot exe flac gguf gif gz heic ico iso jar jpeg jpg mkv mov mp3 mp4 " +
    "npy npz o ogg onnx otf parquet pdf pkl png psd pt pth pyc pyo rar safetensors so sqlite sqlite3 tar tgz tif tiff " +
    "ttf war wasm wav webm webp woff woff2 xz zip zst"
  ).split(" ")
);
const DATE_SUFFIX = /-(20\d{6}|\d{4}-\d{2}-\d{2}|\d{4})$/;
const IGNORE_MARKER = "llm-hub-ignore";
// An id is a whole token: not glued to letters, digits, "_" or "-", and a "." only
// separates when nothing token-like follows it (so "gpt-4.1." ends a sentence, while
// "gpt-4" inside "gpt-4.1" and "claude-x" inside "anthropic.claude-x" are other ids).
const TOKEN_CONTINUES = String.raw`(?![\w-]|\.[\w-])`;
const TOKEN_BEFORE = /[\w-]\.?$/;

/**
 * The ids to look for. Each known API id of a deprecated or retired model counts,
 * and so does its undated alias ("gpt-4o" for "gpt-4o-2024-08-06"), as long as the
 * engine resolves that spelling to a deprecated or retired model: the scanner
 * never flags an id that `check` would call current.
 */
export function lifecycleIndex(catalog) {
  const { models, today } = catalog;
  const ids = new Map();
  for (const model of models) {
    if (model.status !== "deprecated" && model.status !== "retired") continue;
    for (const { id } of model.call || []) {
      for (const spelling of new Set([id, id.replace(DATE_SUFFIX, "")])) {
        if (!spelling || ids.has(spelling)) continue;
        const owner = engine.resolve(models, spelling);
        if (!owner || (owner.status !== "deprecated" && owner.status !== "retired")) continue;
        ids.set(spelling, {
          model: owner.name,
          provider: owner.provider_name,
          status: owner.status,
          deprecated: owner.deprecated ?? null,
          retires: owner.retires ?? null,
          days_left: owner.retires ? daysBetween(today, owner.retires) : null,
          replaced_by: owner.replaced_by ?? null,
          // "o3" or "command" could be an ordinary word; such ids need model-like surroundings.
          ambiguous: spelling.length < 4 || /^[A-Za-z]+$/.test(spelling),
        });
      }
    }
  }
  // Longest first, so the regex settles on the longest id that is a whole token.
  const longestFirst = [...ids.keys()].sort((a, b) => b.length - a.length || (a < b ? -1 : 1));
  const escaped = longestFirst.map((id) => id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = ids.size ? new RegExp(`(?:${escaped.join("|")})${TOKEN_CONTINUES}`, "g") : null;
  return { ids, pattern };
}

function daysBetween(start, end) {
  const parse = (value) => Date.UTC(+value.slice(0, 4), +value.slice(5, 7) - 1, +value.slice(8, 10));
  return Math.round((parse(end) - parse(start)) / 86400000);
}

function readsAsModelId(text, start, end, lineStart) {
  const lead = text.slice(Math.max(lineStart, start - 40), start);
  if (/model/i.test(lead)) return true;
  // The end of a quoted string with no spaces before it: "o3" or "openai/o3".
  return /["'`]/.test(text[end] || "") && /["'`][^\s"'`]*$/.test(lead);
}

/** Every flagged id in `text`, as { id, line, column } with 1-based positions. */
export function scanText(text, index) {
  const { ids, pattern } = index;
  const hits = [];
  if (!pattern) return hits;
  pattern.lastIndex = 0;
  let line = 1;
  let lineStart = 0;
  let lineEnd = -2; // not looked for yet; -1 once the last line is reached
  // The ignore marker is looked for once per file with a hit, then once per line with a hit.
  let marked = null;
  let checkedLine = 0;
  let ignored = false;
  for (let match = pattern.exec(text); match; match = pattern.exec(text)) {
    const start = match.index;
    if (start && TOKEN_BEFORE.test(text.slice(Math.max(0, start - 2), start))) {
      pattern.lastIndex = start + 1;
      continue;
    }
    if (lineEnd === -2) lineEnd = text.indexOf("\n");
    while (lineEnd !== -1 && lineEnd < start) {
      line += 1;
      lineStart = lineEnd + 1;
      lineEnd = text.indexOf("\n", lineStart);
    }
    const id = match[0];
    if (ids.get(id).ambiguous && !readsAsModelId(text, start, start + id.length, lineStart)) continue;
    marked ??= text.includes(IGNORE_MARKER);
    if (marked && checkedLine !== line) {
      ignored = text.slice(lineStart, lineEnd === -1 ? text.length : lineEnd).includes(IGNORE_MARKER);
      checkedLine = line;
    }
    if (marked && ignored) continue;
    hits.push({ id, line, column: start - lineStart + 1 });
  }
  return hits;
}

function skippedFile(name) {
  const extension = name.slice(name.lastIndexOf(".") + 1).toLowerCase();
  return LOCK_FILE.test(name) || GENERATED_FILE.test(name) || BINARY_EXTENSIONS.has(extension);
}

/** Files under `roots`, in a stable order. A file named directly is always included. */
function* walk(roots) {
  for (const root of roots) {
    const info = statSync(root, { throwIfNoEntry: false });
    if (!info) throw new Error(`No such file or directory: ${root}`);
    if (!info.isDirectory()) {
      yield root;
      continue;
    }
    const pending = [root];
    while (pending.length) {
      const directory = pending.pop();
      let entries;
      try {
        entries = readdirSync(directory, { withFileTypes: true });
      } catch {
        continue; // unreadable directory
      }
      // A virtualenv can have any name; its marker file gives it away.
      if (entries.some((entry) => entry.name === "pyvenv.cfg")) continue;
      entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
      const below = [];
      for (const entry of entries) {
        const full = path.join(directory, entry.name);
        if (entry.isDirectory()) {
          if (!SKIPPED_DIRECTORIES.has(entry.name)) below.push(full);
        } else if (entry.isFile() && !skippedFile(entry.name)) {
          yield full;
        }
      }
      pending.push(...below.reverse());
    }
  }
}

/** The file as text, or null when it is too large, unreadable or binary. */
function readText(file) {
  let handle;
  try {
    handle = openSync(file, "r");
    const { size } = fstatSync(handle);
    if (size > MAX_FILE_BYTES) return null;
    const buffer = Buffer.allocUnsafe(size);
    const read = readSync(handle, buffer, 0, size, 0);
    const content = read === size ? buffer : buffer.subarray(0, read);
    if (content.subarray(0, 8000).includes(0)) return null;
    return content.toString("utf8");
  } catch {
    return null;
  } finally {
    if (handle !== undefined) closeSync(handle);
  }
}

/** Scan files and directories. Returns { findings, files } with paths relative to `base`. */
export function scanPaths(roots, catalog, { base = process.cwd() } = {}) {
  const index = lifecycleIndex(catalog);
  const findings = [];
  const seen = new Set();
  let files = 0;
  for (const file of walk(roots)) {
    const absolute = path.resolve(file);
    if (seen.has(absolute)) continue; // roots may overlap
    seen.add(absolute);
    const text = readText(file);
    if (text === null) continue;
    files += 1;
    const hits = scanText(text, index);
    if (!hits.length) continue;
    // Relative to `base` when the file is under it, otherwise as the caller named it.
    const relative = path.relative(base, absolute);
    const inside = relative && !relative.startsWith("..") && !path.isAbsolute(relative);
    const shown = (inside ? relative : file).split(path.sep).join("/");
    for (const hit of hits) {
      const { ambiguous, ...facts } = index.ids.get(hit.id);
      findings.push({ file: shown, line: hit.line, column: hit.column, id: hit.id, ...facts });
    }
  }
  // Ordered by path; the sort is stable, so positions within a file stay in reading order.
  findings.sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0));
  return { findings, files };
}

/** Findings that should fail the run. */
export function failing(findings, { failOn = "retired", failWithinDays = null } = {}) {
  return findings.filter(
    (finding) =>
      finding.status === "retired" ||
      failOn === "deprecated" ||
      (failWithinDays != null && finding.days_left != null && finding.days_left <= failWithinDays)
  );
}

/** One line per finding: what the id is, where it stands and what replaces it. */
function describe(finding, words) {
  const say = MESSAGES[words.lang];
  let dates = say.noRetirementDate;
  if (finding.status === "retired") dates = finding.retires ? say.retired(finding.retires, -finding.days_left) : "";
  else if (finding.retires) dates = say.retires(finding.retires, finding.days_left);
  const next = finding.replaced_by ? say.replacement(finding.replaced_by) : say.noReplacement(finding.id);
  const sentences = say.sentences([words.verdict(finding.status), dates, next]);
  return `${finding.id} (${finding.model}, ${finding.provider})${say.colon}${sentences}`;
}

export function summarize(findings, files, failed, lang = "en") {
  const say = MESSAGES[lang];
  if (!findings.length) return say.scanClean(files);
  return say.scanSummary({
    retired: findings.filter((finding) => finding.status === "retired").length,
    deprecated: findings.filter((finding) => finding.status === "deprecated").length,
    hitFiles: new Set(findings.map((finding) => finding.file)).size,
    files,
    failed,
  });
}

const escapeData = (value) => String(value).replace(/%/g, "%25").replace(/\r/g, "%0D").replace(/\n/g, "%0A");
const escapeProperty = (value) => escapeData(value).replace(/:/g, "%3A").replace(/,/g, "%2C");

/** GitHub workflow commands: an error for each retired id, a warning for each deprecated one. */
export function githubAnnotations(findings, catalog, lang = "en") {
  const words = vocabulary(catalog, lang);
  return findings.map((finding) => {
    const level = finding.status === "retired" ? "error" : "warning";
    const place = `file=${escapeProperty(finding.file)},line=${finding.line},col=${finding.column}`;
    return `::${level} ${place}::${escapeData(describe(finding, words))}`;
  });
}

export function textReport(findings, catalog, lang = "en") {
  const words = vocabulary(catalog, lang);
  return findings.map((finding) => `${finding.file}:${finding.line}:${finding.column}  ${describe(finding, words)}`);
}
