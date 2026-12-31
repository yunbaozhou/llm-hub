# Repository Guidelines

## Project Structure & Module Organization

`docs/product-requirements.md` defines product scope and acceptance criteria; `docs/technical-design.md` defines the architecture. Read both before changing behavior.

Application code lives under `src/llm_hub/`: keep HTTP contracts in `api/`, published queries in `catalog/`, provider integrations in `connectors/`, and ingestion rules in `pipeline/`. The strength taxonomy is in `domain/strengths.py`; curated flagship profiles are JSON files in `data/flagships/` (see `docs/flagship-data.md`); `catalog/intel.py` is the read model shared by the strengths API, `mcp_server.py` and the server-rendered pages in `web.py`. Page collection is split the same way: `connectors/pages.py` downloads one official page and turns it into lines, `pipeline/collect.py` decides what those lines confirm. Templates and browser assets are in `templates/` and `static/`. Mirror behavior under `tests/`.

Three browser files are also loaded by the Node command line in `bin/` and have a Python twin, kept equal by parity tests: `static/engine.js` and `catalog/engine.py` (the decision rules), `static/briefs.js` and `catalog/briefs.py` (wording of migration briefs and price steps), `static/exporters.js` and `catalog/exporters.py` (gateway configuration). Change both sides together. Sentences that explain an engine result live in the catalog texts (`domain/strengths.py`), in both languages.

The service keeps the catalog on the server. Interactive pages post to `/web/query` (`web_queries.py`): free, answered only to a page this service rendered (signed token, same origin, per-visitor rate), and returning only the model records an answer shows. `/v1` and `/mcp` take a subscription key when `api_key_required` (`subscriptions.py`: one annual plan; keys belong to a subscription). The static site build is the other mode: there `desk.js` computes in the browser from one data file. A new page query needs both sides: a handler in `web_queries.py` and the matching entry in `local` in `static/desk.js`. See `docs/subscription-service.md`.

`engine.review` reports on the caller's own models (the page `/watch`, `GET /v1/briefing`, the MCP tool `review_models`, `llm-hub brief`); what changed comes from the catalog document's `changes`, which the static build takes from its change history and the service from its own record (`catalog/recorded.py`, written at start-up and by `llm-hub notify`). Subscribers' watchlists and their delivery are in `watchlists.py`. Sentences about a route or a review are built in `briefs.py` / `static/briefs.js` from codes; add a code and its text together, in both languages. Two commands exist only in `bin/` because they work on the user's machine with the user's data: `doctor.mjs` (calls the user's endpoints with the user's key; plans by default, sends only with `--run`, never prints or stores a key) and `savings.mjs` (reads a usage export).

Interface text is written in Chinese and passed through `t()` in templates and `T()` in scripts; its English text goes in `i18n.py` and `static/texts.js`. `tests/test_i18n.py` fails on a string without an English entry and on Chinese left in an English page. Do not commit runtime snapshots, credentials, databases, or generated artifacts.

## Build, Test, and Development Commands

- `uv sync --extra dev` installs Python 3.12 dependencies.
- `uv run alembic upgrade head` applies schema migrations.
- `uv run llm-hub init-db` loads the bootstrap catalog idempotently.
- `uv run llm-hub mcp` serves the catalog to an MCP client over stdio; the web service serves the same tools at `/mcp`.
- `uv run llm-hub derive-strengths` rebuilds rule-derived and benchmark-ranked strengths.
- `uv run llm-hub watch` reports new releases, records due for re-verification and retirements ahead; `uv run llm-hub lifecycle` applies deprecation notices from `data/lifecycle/`. See `docs/data-operations.md`.
- `uv run llm-hub sync-measurements` refreshes independent measurements from Epoch AI's open data.
- `uv run llm-hub collect` reads the official pages registered in the data files and checks every recorded price, context window, output limit and notice date against them; it reports and never edits data. See `docs/data-collection.md`.
- Catalog upkeep follows `ops/data-maintenance.md` (walk-through with examples: `ops/agent-tutorial.md`); run `uv run python scripts/maintenance_gate.py` before pushing a data update.
- `uv run uvicorn llm_hub.main:app --reload` starts the local service.
- `uv run pytest` runs tests; `uv run ruff check .` and `uv run mypy src` run static checks.
- `npm ci` then `npm test` runs the Node tests in `tests/js` (pytest also runs them when `node_modules` is present). `node bin/llm-hub.mjs --help` lists the command line.
- `uv run python scripts/build_pages_demo.py` writes the static site (both languages, data files, change history, sitemap) to `dist/pages`; with `LLM_HUB_SERVICE_URL` set it writes redirects to that service instead.
- `uv run llm-hub subscription create|list|renew|cancel|new-key` manages annual API and MCP subscriptions.
- `uv run llm-hub notify [--dry-run]` records what changed in the catalog and sends watchlist briefings that have news (run daily).
- `docker compose up --build` starts PostgreSQL, Redis, API, worker, and scheduler.

## Coding Style & Naming Conventions

Use four-space indentation and type annotations for Python. Prefer `snake_case` for modules, functions, and fields; `PascalCase` for classes; and lowercase, stable slugs for external identifiers. Keep connectors responsible for fetching and initial conversion only. Shared lifecycle mapping, validation, evidence handling, and publishing rules belong in the common pipeline. Preserve API v1 field names and distinguish missing values (`null`) from empty collections. Every strength needs a basis (`benchmark`, `provider_declared` or `rule_derived`) and an evidence link; never add a score of our own.

## Testing Guidelines

Use `pytest` conventions (`test_*.py`, `Test*`, and `test_*`). Add connector contract tests using fixed official-response samples, unit tests for normalization and resolution rules, pipeline integration tests from immutable snapshots, and API contract tests against OpenAPI. Assert rules, not data: a test that pins a fact the catalog may correct later (a model list, a missing price) blocks valid updates. Verify idempotent retries, stable cursor pagination, quarantine behavior, and that a single missing fetch never retires published data.

## Commit & Pull Request Guidelines

No Git history is available to infer an established commit convention. Use short, imperative, scoped commit subjects (for example, `Add OpenAI connector contract tests`). Keep commits focused. Pull requests should describe the requirement addressed, data/API impact, verification commands and results, migration or configuration changes, and remaining risks. Include screenshots for catalog UI changes and sample responses for API changes.

## Security & Data Integrity

Never commit secrets. Restrict collectors to registered official domains, revalidate redirects to prevent SSRF, and retain field-level provenance. Changes to schemas, authentication, public APIs, or publishing transactions require explicit review before implementation.
