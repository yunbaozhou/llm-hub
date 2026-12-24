# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

**What each large language model is good at, with evidence.** LLM Hub collects every model's
strengths, API identifiers, context limits and prices into one sourced reference. People pick
a model by task, read its profile and compare candidates. Agents ask the same questions over
MCP and REST.

[简体中文](README.zh-CN.md) · [Try the demo](https://yunbaozhou.github.io/llm-hub/) · [Quick start](#quick-start) · [Connect an agent](#connect-an-agent-mcp) · [REST API](#rest-api) · [Contributing](CONTRIBUTING.md)

![Home page listing candidate models, with evidence, after choosing software engineering and long-horizon agents](docs/screenshots/home.png)

The web interface is in Chinese. The API and MCP tools answer in English or Chinese (`lang`).

## How this differs from a leaderboard

LLM Hub does not score models. Each strength rests on one of three kinds of evidence and links
to its source:

| Mark | Basis | Meaning |
| --- | --- | --- |
| ● | `benchmark` | A published benchmark score, labelled independent or vendor-run |
| ○ | `provider_declared` | Positioning stated in the vendor's official documentation |
| ◌ | `rule_derived` | Follows from verified specs by a fixed rule; the threshold is stated |

No mark means the catalog holds no evidence for that strength, not that the model lacks it.
Every record also carries a freshness state. Records not verified for over a year are flagged
and left out of recommendations by default.

**Current data**: 24 flagship models from 11 providers, verified on 2026-12-24, plus 80
historical records from May 2025. Coverage, sources and known gaps are in the
[data guide](docs/flagship-data.md) (Chinese). Prices and availability move fast, so check the
vendor's documentation before you commit to one.

<details>
<summary>More screenshots</summary>

**Model profile**: strengths with sources, specs, price tiers and API ids per channel.

![Profile page for GPT-6.3 Astra](docs/screenshots/profile.png)

**Side-by-side comparison**: each cell shows that model's strongest evidence for the row.

![Comparison table for three models](docs/screenshots/compare.png)

**API and MCP**: setup notes and a console that sends live requests (dark mode).

![Developer page console](docs/screenshots/developers.png)

<img src="docs/screenshots/mobile.png" width="320" alt="Model profile on a phone">

</details>

## Quick start

Install Git and [uv](https://docs.astral.sh/uv/), with Python 3.12 or later. These commands
create a local SQLite database and load the bundled data. No provider keys are needed.

```sh
git clone https://github.com/yunbaozhou/llm-hub.git
cd llm-hub
uv sync --locked --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
uv run uvicorn llm_hub.main:app --reload
```

Open <http://127.0.0.1:8000/>. You can rerun `init-db`. For a database from an earlier version,
run `uv run alembic upgrade head` first.

| Page | Path |
| --- | --- |
| Pick a model by task | `/` |
| Model list and profiles | `/models`, `/models/{slug}` |
| Compare | `/compare?models=gpt-6.2-sol,claude-sonnet-5-6` |
| Providers | `/providers` |
| API and MCP guide with a console | `/developers` |
| Maintenance console | `/admin` |

## Connect an agent (MCP)

With the service running, the MCP endpoint is `http://127.0.0.1:8000/mcp` (Streamable HTTP):

```json
{
  "mcpServers": {
    "llm-hub": { "type": "http", "url": "http://127.0.0.1:8000/mcp" }
  }
}
```

Or run it over stdio without the web service. The first start loads the bundled data:

```json
{
  "mcpServers": {
    "llm-hub": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/yunbaozhou/llm-hub", "llm-hub", "mcp"]
    }
  }
}
```

| Tool | Use |
| --- | --- |
| `recommend_models` | Rank models for a task or a set of strengths, within hard constraints on context, modalities, open weights and price |
| `get_model` | One model's full profile; `model` accepts an API model id |
| `compare_models` | Two to four models side by side, with a strength matrix |
| `search_models` | Find models by name, API id, provider or strength |
| `list_strengths` | Strength dimensions, evidence bases and benchmarks |
| `list_changes` | Recent catalog changes |

Every tool is read-only and accepts `lang` (`en` or `zh`). The server also exposes the
resources `llmhub://strengths` and `llmhub://models/{model}` and the prompt `choose_model`.

## REST API

```sh
# Which model fits this task?
curl "http://127.0.0.1:8000/v1/recommendations?task=refactor%20a%20large%20codebase&limit=3"

# What is this model good at? Look it up by API model id.
curl "http://127.0.0.1:8000/v1/models/claude-opus-5-6/profile"

# How do two candidates differ?
curl "http://127.0.0.1:8000/v1/comparisons?models=gpt-6.2-sol,grok-4.7"
```

| Endpoint | Use |
| --- | --- |
| `GET /v1/recommendations` | Recommend models for a task. `method` in the response states the ordering rule |
| `GET /v1/models/{id}/profile` | Strengths with sources, API ids, limits, price and freshness |
| `GET /v1/comparisons` | Side-by-side comparison |
| `GET /v1/models` | Compact model cards, filtered by `q`, `provider` or `strength` |
| `GET /v1/strengths` | Strength dimensions, evidence bases and benchmarks |
| `GET /v1/model-versions`, `/v1/model-versions/{id}` | Full records with field-level evidence, cursor-paginated |
| `GET /v1/providers`, `/v1/channels`, `/v1/model-families`, `/v1/offerings` | Providers, channels, families and offerings |
| `GET /v1/changes` | Incremental changes |

Recommendations are ordered by how many requested strengths have evidence, then by evidence
weight, then by recency. There is no proprietary score. Free-text `task` is mapped to strengths
by fixed keywords, and the mapping is returned in `query.interpreted_from_task`. Unknown values
are `null`. See the [OpenAPI definition](http://127.0.0.1:8000/v1/openapi.json) for parameters
and types, and `/llms.txt` for an index written for agents.

## Data sources and upkeep

- **Flagship profiles** live in `src/llm_hub/data/flagships/`, one JSON file per provider, each
  naming its verification date and sources. To add or correct a model, follow the
  [data guide](docs/flagship-data.md).
- **Daily watch and retirement rules**: a GitHub Actions job looks for new releases, records
  due for re-verification and retirements ahead, and keeps one issue up to date. Deprecation
  and retirement dates take effect on their own. See [data operations](docs/data-operations.md)
  (Chinese).
- **Automated collection**: the scheduler checks registered official sources and the pipeline
  validates changes before publishing. Empty or sharply reduced batches are quarantined, and a
  single missed fetch never retires a model. Set `LLM_HUB_PROVIDER_API_KEYS` (JSON keyed by
  provider) to enable supported model-list APIs.
- **Optional imports**: [AI Release Tracker](docs/aireleasetracker/README.md),
  [native API identifiers](docs/api-model-codes/README.md) and the
  [catalog audit](docs/data-completeness/README.md).

## Deployment and configuration

To run PostgreSQL, Redis, the API, Celery workers and the scheduler, copy
[.env.example](.env.example) to `.env`, replace the placeholders and run
`docker compose up --build`. The default Compose settings are for local development.

| Setting | Purpose |
| --- | --- |
| `LLM_HUB_PUBLIC_BASE_URL` | Public origin shown in page snippets and `llms.txt` |
| `LLM_HUB_REQUIRE_API_KEY` | Require `X-API-Key` on `/v1` and `/mcp` (MCP also accepts `Authorization: Bearer`). The in-page console cannot send a key, so it returns 401 |
| `LLM_HUB_BOOTSTRAP_API_KEY` | Initial read-only API key |
| `LLM_HUB_MCP_ALLOWED_HOSTS` | Hostnames allowed to reach `/mcp`, as a JSON list. Set this for public deployments |
| `LLM_HUB_ADMIN_API_KEY` | Separate key for the [maintenance console](http://127.0.0.1:8000/admin) |
| `LLM_HUB_CURSOR_SECRET` | Signs pagination cursors |

In production, set `LLM_HUB_ENVIRONMENT=production`, use a random cursor secret, replace
development credentials and enable authentication in the service or gateway. Never commit
secrets.

## Contributing

Read the [contributing guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md). Use
the [issue templates](https://github.com/yunbaozhou/llm-hub/issues/new/choose) for bugs,
feature ideas and catalog corrections. Report security issues privately as described in the
[security policy](SECURITY.md).

The [product plan](docs/product-requirements.md) and
[technical design](docs/technical-design.md) describe the design (Chinese). The
[maintenance addendum](docs/manual-maintenance-addendum.md) sets the scope of manual edits.

## License

Original code and documentation are released under the [MIT License](LICENSE). See the
[third-party notices](THIRD_PARTY_NOTICES.md) for provider logos, trademarks, fonts and
external material.
