// The package as `npx github:yunbaozhou/llm-hub` installs it: what the tarball holds,
// and that everything except `mcp` runs from it with no dependencies installed.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

import { fakeCatalog, ROOT, tempDir, TODAY, writeCatalog, writeTree } from "./helpers.mjs";

const manifest = JSON.parse(readFileSync(path.join(ROOT, "package.json"), "utf8"));

/** Modules reached from `file` through static imports; `import()` calls are not followed. */
function staticImports(file, seen = new Map()) {
  if (seen.has(file)) return seen;
  const source = readFileSync(file, "utf8");
  const specifiers = [...source.matchAll(/^(?:import|export)\s(?:[^"';]*?\sfrom\s+)?["']([^"']+)["']/gm)].map(
    (match) => match[1]
  );
  seen.set(file, specifiers);
  for (const specifier of specifiers) {
    if (specifier.startsWith(".")) staticImports(path.resolve(path.dirname(file), specifier), seen);
  }
  return seen;
}

test("the manifest names the command, the Node version and only the MCP SDK with its schema library", () => {
  assert.equal(manifest.name, "llm-hub");
  assert.deepEqual(manifest.bin, { "llm-hub": "bin/llm-hub.mjs" });
  assert.equal(manifest.engines.node, ">=20");
  assert.deepEqual(Object.keys(manifest.dependencies).sort(), ["@modelcontextprotocol/server", "zod"]);
  // Any of these makes npm clone the repository and run a full install with dev
  // dependencies before it packs a git dependency; there must be nothing to build.
  for (const script of ["prepare", "prepack", "postinstall", "install", "preinstall", "build"]) {
    assert.equal(manifest.scripts?.[script], undefined, script);
  }
  assert.equal(manifest.workspaces, undefined);
  // "type": "module" would make Node read the UMD engine and tests/engine_parity.js as ES modules.
  assert.equal(manifest.type, undefined);
  assert.match(readFileSync(path.join(ROOT, "bin", "llm-hub.mjs"), "utf8"), /^#!\/usr\/bin\/env node\n/);
});

test("only the mcp command loads the MCP SDK", () => {
  const graph = staticImports(path.join(ROOT, "bin", "llm-hub.mjs"));
  const external = [...graph.values()]
    .flat()
    .filter((specifier) => !specifier.startsWith(".") && !specifier.startsWith("node:"));
  assert.deepEqual(external, [], "scan, check, decide and route must run on Node's built-ins alone");
  assert.ok(![...graph.keys()].some((file) => file.endsWith("mcp.mjs")));
  assert.ok(graph.size >= 5, "the import graph was followed");
  const server = staticImports(path.join(ROOT, "bin", "mcp.mjs"));
  assert.ok([...server.values()].flat().includes("@modelcontextprotocol/server"));
});

test("the tarball holds what the command needs and runs without node_modules", (t) => {
  const directory = tempDir();
  const packed = spawnSync("npm", ["pack", "--json", "--pack-destination", directory], {
    cwd: ROOT,
    encoding: "utf8",
    shell: process.platform === "win32",
  });
  if (packed.error || packed.status !== 0) return t.skip("npm is not available");
  const [{ filename, files }] = JSON.parse(packed.stdout);
  const paths = files.map((item) => item.path);
  // The engine, the brief wording and the exporters are the site's own files, loaded as they are.
  const shared = ["engine.js", "briefs.js", "exporters.js"].map((name) => `src/llm_hub/static/${name}`);
  for (const needed of ["package.json", "LICENSE", "bin/llm-hub.mjs", "bin/mcp.mjs", ...shared]) {
    assert.ok(paths.includes(needed), needed);
  }
  const extra = paths.filter(
    (item) =>
      !/^bin\/[\w.-]+$/.test(item) && !/^(README[\w.-]*|LICENSE|package\.json)$/.test(item) && !shared.includes(item)
  );
  assert.deepEqual(extra, [], "the tarball carries files the command does not need");
  for (const name of readdirSync(path.join(ROOT, "bin"))) assert.ok(paths.includes(`bin/${name}`), name);

  const unpacked = spawnSync("tar", ["-xzf", path.join(directory, filename), "-C", directory]);
  if (unpacked.error || unpacked.status !== 0) return t.skip("tar is not available");
  const bin = path.join(directory, "package", "bin", "llm-hub.mjs");
  const run = (args, cwd = directory) =>
    spawnSync(process.execPath, [bin, ...args], {
      cwd,
      encoding: "utf8",
      input: "",
      env: { ...process.env, LLM_HUB_TODAY: TODAY },
    });

  assert.equal(run(["--version"]).stdout, `${manifest.version}\n`);
  const catalog = writeCatalog(fakeCatalog(), directory);
  const tree = writeTree(path.join(directory, "repo"), { "app.py": 'model = "old-model-20240101"\n' });
  const scan = run(["scan", "--github", "--catalog", catalog], tree);
  assert.equal(scan.status, 1, scan.stderr);
  assert.match(scan.stdout, /^::error file=app\.py,line=1,col=10::old-model-20240101 /);
  assert.equal(JSON.parse(run(["check", "gpt-4.1", "--json", "--catalog", catalog]).stdout).verdict, "deprecated");

  // Without the SDK anywhere above the unpacked copy, mcp says how to get it.
  const reachable = [];
  for (let at = path.dirname(bin); at !== path.dirname(at); at = path.dirname(at))
    reachable.push(path.join(at, "node_modules", "@modelcontextprotocol", "server"));
  if (!reachable.some((candidate) => existsSync(candidate))) {
    const mcp = run(["mcp", "--catalog", catalog]);
    assert.equal(mcp.status, 2);
    assert.match(mcp.stderr, /needs the MCP SDK.*npm install.*npx -y github:yunbaozhou\/llm-hub mcp/s);
  }
});
