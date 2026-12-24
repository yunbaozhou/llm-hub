# Contributing to LLM Hub

Thank you for helping improve LLM Hub. Contributions should preserve the
catalog's traceability, stable API contracts, and evidence-first data rules.

## Before you start

Please search existing issues and pull requests before opening a new one. For
large changes, open an issue first so the design and scope can be discussed.
Report vulnerabilities through the [security policy](SECURITY.md). Please
follow the [code of conduct](CODE_OF_CONDUCT.md) in all project spaces.

## Development setup

Use Python 3.12 or newer and `uv`.

```powershell
uv sync --locked --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
```

## Checks

Run focused tests while developing, then run the checks used by CI.

```powershell
uv run pytest
uv run ruff check src tests alembic --select E4,E7,E9,F
uv build
docker build --tag llm-hub:ci .
```

CI also checks the license files in the wheel. Full lint and type reports
are advisory while existing findings remain. Check for new findings in the
files you touched and explain any remaining issues in your pull request.

```powershell
uv run ruff check .
uv run mypy src
```

## Catalog changes

- For a correction, include the provider, exact model version, affected
  field, and a public source that supports the proposed value.
- Keep fetching and initial conversion in `src/llm_hub/connectors/`.
  Put validation, evidence and publishing rules in `src/llm_hub/pipeline/`.
- Use small, reproducible test fixtures. Check that retries are idempotent
  and a missing fetch cannot retire a published model.

Changes that affect API responses, persistence, connectors, or publishing
rules should include focused regression tests. Do not commit secrets,
databases, raw source snapshots, browser profiles, or generated reports.

## Pull requests

Keep each pull request focused and explain the requirement it addresses. The
description should cover data or API impact, tests run, configuration or
migration changes, and remaining risks. Include screenshots for catalog UI
changes and representative responses for API changes.

Use a short imperative title. Reviewers will check behavior, compatibility,
security, provenance, and whether unrelated files were changed.

By submitting an original contribution, you agree to license it under the
[MIT License](LICENSE). Document any third-party material and its terms in
[third-party notices](THIRD_PARTY_NOTICES.md).
