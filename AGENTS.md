# Repository Guidelines

## Project Structure & Module Organization

`docs/product-requirements.md` defines product scope and acceptance criteria; `docs/technical-design.md` defines the architecture. Read both before changing behavior.

Application code lives under `src/llm_hub/`: keep HTTP contracts in `api/`, published queries in `catalog/`, provider integrations in `connectors/`, and ingestion rules in `pipeline/`. The strength taxonomy is in `domain/strengths.py`; curated flagship profiles are JSON files in `data/flagships/` (see `docs/flagship-data.md`); `catalog/intel.py` is the read model shared by the strengths API, `mcp_server.py` and the server-rendered pages in `web.py`. Templates and browser assets are in `templates/` and `static/`. Mirror behavior under `tests/`. Do not commit runtime snapshots, credentials, databases, or generated artifacts.

## Build, Test, and Development Commands

- `uv sync --extra dev` installs Python 3.12 dependencies.
- `uv run alembic upgrade head` applies schema migrations.
- `uv run llm-hub init-db` loads the bootstrap catalog idempotently.
- `uv run llm-hub mcp` serves the catalog to an MCP client over stdio; the web service serves the same tools at `/mcp`.
- `uv run llm-hub derive-strengths` rebuilds rule-derived and benchmark-ranked strengths.
- `uv run llm-hub watch` reports new releases, records due for re-verification and retirements ahead; `uv run llm-hub lifecycle` applies deprecation notices from `data/lifecycle/`. See `docs/data-operations.md`.
- `uv run llm-hub sync-measurements` refreshes independent measurements from Epoch AI's open data.
- Catalog upkeep follows `ops/data-maintenance.md`; run `uv run python scripts/maintenance_gate.py` before pushing a data update.
- `uv run uvicorn llm_hub.main:app --reload` starts the local service.
- `uv run pytest` runs tests; `uv run ruff check .` and `uv run mypy src` run static checks.
- `docker compose up --build` starts PostgreSQL, Redis, API, worker, and scheduler.

## Coding Style & Naming Conventions

Use four-space indentation and type annotations for Python. Prefer `snake_case` for modules, functions, and fields; `PascalCase` for classes; and lowercase, stable slugs for external identifiers. Keep connectors responsible for fetching and initial conversion only. Shared lifecycle mapping, validation, evidence handling, and publishing rules belong in the common pipeline. Preserve API v1 field names and distinguish missing values (`null`) from empty collections. Every strength needs a basis (`benchmark`, `provider_declared` or `rule_derived`) and an evidence link; never add a score of our own.

## Testing Guidelines

Use `pytest` conventions (`test_*.py`, `Test*`, and `test_*`). Add connector contract tests using fixed official-response samples, unit tests for normalization and resolution rules, pipeline integration tests from immutable snapshots, and API contract tests against OpenAPI. Verify idempotent retries, stable cursor pagination, quarantine behavior, and that a single missing fetch never retires published data.

## Commit & Pull Request Guidelines

No Git history is available to infer an established commit convention. Use short, imperative, scoped commit subjects (for example, `Add OpenAI connector contract tests`). Keep commits focused. Pull requests should describe the requirement addressed, data/API impact, verification commands and results, migration or configuration changes, and remaining risks. Include screenshots for catalog UI changes and sample responses for API changes.

## Security & Data Integrity

Never commit secrets. Restrict collectors to registered official domains, revalidate redirects to prevent SSRF, and retain field-level provenance. Changes to schemas, authentication, public APIs, or publishing transactions require explicit review before implementation.
