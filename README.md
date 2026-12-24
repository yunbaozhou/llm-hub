# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

Find the API identifier for a model release, check its lifecycle, and follow
each capability back to its source. LLM Hub exposes the same catalog through
a searchable web interface and a versioned, read-only JSON API.

[简体中文](README.zh-CN.md) · [Try the demo](https://yunbaozhou.github.io/llm-hub/) · [Quick start](#quick-start) · [API examples](#api-examples) · [Releases](https://github.com/yunbaozhou/llm-hub/releases) · [Contributing](CONTRIBUTING.md)

**Alpha** · The [read-only demo](https://yunbaozhou.github.io/llm-hub/) uses
80 model versions from 25 providers, verified on `2025-05-08`. Search for
`gpt-4.1-mini` and expand the result to see the source behind each field.
Check current availability and pricing with the provider.

![Local model catalog with filters, API IDs, context windows and release dates](docs/screenshots/catalog.png)

<details>
<summary>More screenshots of the local app</summary>

**Provider directory** — Filter by region and country to find a provider's releases.

![Provider directory showing region filters and coverage](docs/screenshots/providers.png)

**API workbench** — Inspect a real response from the local FastAPI server.

![Interactive providers request and JSON response in dark mode](docs/screenshots/api.png)

**Mobile catalog**

<img src="docs/screenshots/mobile.png" width="320" alt="Mobile catalog with search and filters in dark mode">

</details>

The screenshots show the local application in Chinese. GitHub Pages serves
a static preview with in-browser search and filtering. Run the full app for
the interactive API, provider pages and scheduled collection.

## Quick start

Install [uv](https://docs.astral.sh/uv/) and Git. The project uses Python 3.12
or newer. Run these commands in a fresh checkout to start with SQLite.
The bundled data works without provider keys.

```sh
git clone https://github.com/yunbaozhou/llm-hub.git
cd llm-hub
uv sync --locked --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
uv run uvicorn llm_hub.main:app --reload
```

Open the [catalog](http://127.0.0.1:8000/), browse
[providers](http://127.0.0.1:8000/providers), or try the
[interactive API](http://127.0.0.1:8000/api). Repeating `init-db` is safe.

## API examples

Find OpenAI releases with a tool-calling offering, most recent first.

```sh
curl "http://127.0.0.1:8000/v1/model-versions?provider=openai&offering_feature=tool_calling&sort=-release_date&limit=10"
```

Read the results from `data`. If `page.has_more` is true, pass
`page.next_cursor` as `cursor` with the same filters and sort order.
Use the returned model `id` to look up its offerings and evidence.

| Resource | What you can look up |
| --- | --- |
| `GET /v1/providers` and `GET /v1/channels` | Who developed a model and who serves it |
| `GET /v1/model-families` | Related model releases |
| `GET /v1/model-versions` | Releases by provider, lifecycle, modality or capability |
| `GET /v1/model-versions/{id}` | A specific release, its offerings and field evidence |
| `GET /v1/offerings` | Channel-specific API identifiers, features and pricing |
| `GET /v1/changes` | Catalog changes for incremental sync |

A model's `capabilities` describe the release itself. An offering's `features`
describe what a particular API channel exposes. A missing assessment means
unknown. See the [OpenAPI schema](http://127.0.0.1:8000/v1/openapi.json)
for filters, validation errors and field types.

## Data sources

The scheduler queues checks for registered sources. Connectors preserve
snapshots and the pipeline validates changes before publication. Empty or
abnormally small batches go into quarantine. A single missing fetch never
retires a model.

- Configure `LLM_HUB_PROVIDER_API_KEYS` as a JSON object keyed by provider
  slug for supported model-list APIs. Document monitors preserve evidence
  without inferring identifiers from prose.
- [AI Release Tracker imports](docs/aireleasetracker/README.md) are optional
  and labeled as third-party evidence. Run `uv run llm-hub import-airelease <snapshot-directory>`
  only if you have the local snapshot. The repository excludes raw captures.
- [Verified API identifiers](docs/api-model-codes/README.md) map releases to
  native model IDs. The [data audit](docs/data-completeness/README.md)
  explains how gaps and conflicts are handled.

## Local services and configuration

For PostgreSQL, Redis, the API, a Celery worker and the scheduler, copy
[.env.example](.env.example) to `.env`, replace the placeholders, and run
`docker compose up --build`. The Compose file uses local development defaults.

| Setting | Purpose |
| --- | --- |
| `LLM_HUB_REQUIRE_API_KEY` | Require an `X-API-Key` header on catalog requests, including browser requests |
| `LLM_HUB_BOOTSTRAP_API_KEY` | Supply an initial key for the read API |
| `LLM_HUB_ADMIN_API_KEY` | Enable the [maintenance console](http://127.0.0.1:8000/admin) data endpoints with a separate key in the local Python setup |
| `LLM_HUB_CURSOR_SECRET` | Sign pagination cursors |

For production, set `LLM_HUB_ENVIRONMENT=production`, supply a random cursor
secret, replace development credentials and configure authentication at the
service or gateway. Keep secrets outside version control.

**Upgrading an early development database?** The old flat capability arrays
have no migration path. Back up that database and start with a fresh database
for the current schema.

## Contributing

Start with the [contribution guide](CONTRIBUTING.md) and
[code of conduct](CODE_OF_CONDUCT.md). Use the
[issue tracker](https://github.com/yunbaozhou/llm-hub/issues/new/choose)
for bugs, feature requests and catalog corrections. Follow the
[security policy](SECURITY.md) for vulnerabilities.

The [product requirements](docs/product-requirements.md) and
[technical design](docs/technical-design.md) are in Chinese. The
[maintenance addendum](docs/manual-maintenance-addendum.md) supersedes
their original restriction on manual edits.

## License

Original LLM Hub code and documentation are available under the
[MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md)
for provider logos, trademarks and external source material.
