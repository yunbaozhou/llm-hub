# llm-hub command line

One command, no Python and nothing to host: the same decision engine the site runs
(`src/llm_hub/static/engine.js`) over the published catalog.

```sh
npx -y github:yunbaozhou/llm-hub scan                 # deprecated or retired model ids in this repository
npx -y github:yunbaozhou/llm-hub check gpt-4.1        # is this id still safe to call?
npx -y github:yunbaozhou/llm-hub decide --strength coding,agentic --priority balanced
npx -y github:yunbaozhou/llm-hub decide --task "answer questions about long contracts, with citations" --budget 50
npx -y github:yunbaozhou/llm-hub route gpt-6.2-sol anthropic/claude-sonnet-5-6 --strength coding --export litellm
npx -y github:yunbaozhou/llm-hub mcp                  # MCP server over stdio
```

- `check` also says what moving to the replacement changes: price per million tokens, monthly
  cost on the reference workload, context and output limits, and inputs, features and strengths
  lost or gained.
- `decide` and `route` take `--strength` ids, or `--task` with a plain description (English or
  Chinese) that is mapped to strengths by the catalog's keywords; the output names the strengths
  it ranked on. `--budget` leaves out models whose monthly cost is above that many US dollars.
- `route --export <target>` prints the order as configuration for `litellm`, `openrouter`,
  `vercel`, `portkey`, `langchain` or `pydantic-ai`, and names any id that was built by
  convention and should be checked against that tool's own model list.

Needs Node 20 or newer, and git for the `github:` form. `--json` prints JSON, `--lang zh` prints
Chinese, `--help` lists everything. npx looks the branch up again at every start, so the command
follows `main`; write `github:yunbaozhou/llm-hub#<tag or commit>` to pin a version. The first
run installs the package's dependencies (the MCP SDK and its schema library) from the npm registry.

## Catalog

The catalog is read from `--catalog`, else `LLM_HUB_CATALOG`, else
`https://yunbaozhou.github.io/llm-hub/api/catalog.json`. Only `https:` URLs and local
files are accepted. A download is kept in the user's cache directory (`LLM_HUB_CACHE_DIR`
overrides it) for 24 hours; if a later download fails, the cached copy is used and stderr
says so. Dates are compared with today's date in UTC (`LLM_HUB_TODAY=2027-01-31` pins it),
and a retirement date that has passed counts as retired even if the copy at hand is older.
Behind a proxy, set `NODE_USE_ENV_PROXY=1` so that Node honours `HTTPS_PROXY` (Node 24 and recent
Node 22 releases), or point `--catalog` at a local copy.

## scan

`scan [paths...]` reads text files under the paths (default `.`) and reports each model id
whose provider has deprecated or retired it: file, line, column, status, retirement date,
days left and the replacement the provider names.

- An id counts only as a whole token: `gpt-4.1` is found in `"gpt-4.1"`, `model=gpt-4.1,`
  and `openai/gpt-4.1`, not in `gpt-4.1-mini` or `my-gpt-4.1x`. Ids are the API ids the
  catalog lists, plus the undated alias of a dated id (`gpt-4o` for `gpt-4o-2024-08-06`)
  when `check` resolves that alias to a model that is leaving.
- Ids that could be ordinary words (shorter than four characters, or letters only, such as
  `o3`) count only at the end of a quoted string (`"o3"`, `"openai/o3"`) or shortly after the
  word `model` on the same line.
- Add `llm-hub-ignore` to a line to keep it out of the report.
- Skipped: `.git`, `node_modules`, `dist`, `build`, virtualenvs, caches, lock files,
  minified files, binaries and files over 1 MB. A file named on the command line is always read.
- Exit code 1 when a finding meets `--fail-on` (`retired` by default, or `deprecated`), or
  when `--fail-within-days N` is given and a deprecated model retires within N days.
- `--github` prints workflow annotations: an error for each retired id, a warning for each
  deprecated one.

As a GitHub Action, after the step that checks out your repository (no install step; it
runs on the runner's own Node):

```yaml
- uses: yunbaozhou/llm-hub@main
  with:
    paths: src config
    fail-within-days: 30
```

Inputs: `paths` (default `.`), `fail-on`, `fail-within-days`, `catalog`.

## mcp

```json
{ "mcpServers": { "llm-hub": { "command": "npx", "args": ["-y", "github:yunbaozhou/llm-hub", "mcp"] } } }
```

Tools: `decide_model`, `route_models`, `plan_agent_team`, `estimate_cost`, `check_model`,
`list_lifecycle`, `get_model`, `search_models`, `list_strengths`. All are read-only and take
`lang` (`en` or `zh`). The server reloads the catalog hourly, through the same 24-hour cache.

## Layout

`engine.mjs` loads the three files shared with the site (`engine.js` for the rules, `briefs.js`
for migration and price-step wording, `exporters.js` for gateway configuration);
`llm-hub.mjs` parses the command line; `catalog.mjs` loads and caches the catalog;
`scan.mjs` is the scanner; `tools.mjs` holds what each command and MCP tool answers;
`localize.mjs` turns reason codes into sentences with the catalog's texts; `render.mjs`
prints text; `mcp.mjs` is the only module that imports the MCP SDK. Tests are in `tests/js`
(`npm test`), and `tests/test_node_cli.py` runs them against the real catalog.
