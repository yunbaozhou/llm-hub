# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

**Which model to use, answered, with a source for every reason.** LLM Hub is a decision layer
for choosing large language models. Say what the task is and what matters, and get one model,
the rule that chose it, a cheaper or stronger alternative, and a fallback for when it fails.
People use it on the web; agents use the same rules through data files, MCP and REST.

[简体中文](README.zh-CN.md) · [Use it online](https://yunbaozhou.github.io/llm-hub/) · [Quick start](#quick-start) · [Connect an agent](#connect-an-agent) · [REST API](#rest-api) · [Evolution log](docs/evolution-log.md)

Try it without installing anything (Node 20 or later):

```sh
npx -y github:yunbaozhou/llm-hub check gpt-4.1        # still safe to call? what does moving change?
npx -y github:yunbaozhou/llm-hub decide --task "refactor a large codebase"
```

Found an answer that looks wrong? [Tell us](https://github.com/yunbaozhou/llm-hub/issues/new?template=answer_feedback.yml); every answer on the site links to the same form with its address filled in.

![The decision desk answering a request for software engineering and long-horizon agents with one model, reasons, alternatives and fallbacks](docs/screenshots/home-en.png)

The web interface is in Chinese and in [English](https://yunbaozhou.github.io/llm-hub/en/). The data files, API, MCP tools and command line answer in either language.

## Five decisions it takes off your hands

| | Problem | What you get |
| --- | --- | --- |
| **Decide** | Too many models; leaderboards say who is best, not what fits your task | One answer with reasons, by quality, balance or budget |
| **Cost** | Per-token prices hide real spend: tiers, caching and currencies change it | Monthly cost of your workload on every model, with the tier that applies and a warning when a request sits on or near a price step |
| **Staff** | Multi-agent systems overspend by giving every role the largest model | A model per role and a routing table with cross-provider fallbacks |
| **Route** | Your set of models is fixed (your keys, your gateway) and the fallback order is written by gut feel | A primary and an ordered fallback chain from your own list, with retired or unknown ids called out, ready to paste as LiteLLM, OpenRouter, Vercel AI SDK, Portkey, LangChain or Pydantic AI configuration |
| **Check** | Models are deprecated roughly every year and migrations come as a surprise | Status, retirement date and the official replacement for the id you use, and what moving to it changes: price, monthly cost, limits, inputs and features |

How an answer is reached: keep models that are in service, recently verified and within your
hard constraints; prefer more and stronger evidence; break ties with Epoch AI's independent
capability index; when price matters, price your own workload. Fallbacks always come from
other providers. The rules are public pure functions in [Python](src/llm_hub/catalog/engine.py)
and [JavaScript](src/llm_hub/static/engine.js), held together by shared test cases.

## How this differs from a leaderboard

LLM Hub does not score models. Each strength rests on one of three kinds of evidence and links
to its source:

| Mark | Basis | Meaning |
| --- | --- | --- |
| ● | `benchmark` | In the top third of current models measured on an independent benchmark |
| ○ | `provider_declared` | Positioning stated in the vendor's official documentation |
| ◌ | `rule_derived` | Follows from verified specs by a fixed rule; the threshold is stated |

No mark means the catalog holds no evidence for that strength, not that the model lacks it.
Every record also carries a freshness state. Records not verified for over a year are flagged
and left out of recommendations by default.

**Current data**: 82 models in service from 17 providers, plus historical records for lookups
and migrations. Independent data comes from the [Epoch AI Benchmarking Hub](https://epoch.ai/benchmarks)
(task measurements) and [Arena's open leaderboard dataset](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)
(preference votes and real agent sessions, labelled as such), both CC BY 4.0, synced every day; provider statements and prices come from official
documentation and carry a verification date. See the [data guide](docs/flagship-data.md) for
coverage and known gaps. Prices and availability move fast: confirm with the provider before buying.

<details>
<summary>More screenshots</summary>

**Agent team**: a model, a reason and cross-provider fallbacks per role, with a routing table to paste.

![The agent team page](docs/screenshots/team.png)

**Cost**: the monthly cost of one workload on every model, cheapest first.

![The cost page](docs/screenshots/cost.png)

**Lifecycle check**: status, retirement date and replacement for the model id you use.

![The lifecycle page](docs/screenshots/lifecycle.png)

**Route**: a primary and fallback order from your own list of models.

![The route page](docs/screenshots/route.png)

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

## Connect an agent

**Command line (Node 20 or later, nothing to deploy).** The same rules as the site, run on
your machine over the catalog the site publishes every day:

```sh
npx -y github:yunbaozhou/llm-hub check gpt-4.1     # still safe to call? what does moving change?
npx -y github:yunbaozhou/llm-hub decide --task "refactor a large codebase" --budget 50
npx -y github:yunbaozhou/llm-hub route claude-sonnet-5-6 gpt-6.2-sol gemini-helium --strength coding --export litellm
npx -y github:yunbaozhou/llm-hub scan .            # deprecated or retired model ids in your code

# Looking after the models you already use
npx -y github:yunbaozhou/llm-hub brief gpt-4.1 claude-sonnet-5-6 --since 2026-12-01   # what needs action, what changed
npx -y github:yunbaozhou/llm-hub doctor --base-url https://gateway.example/v1 --key-env GATEWAY_KEY gpt-6.2-sol glm-5.3
npx -y github:yunbaozhou/llm-hub route gpt-6.2-sol glm-5.3 --same-endpoint            # one gateway is one point of failure
npx -y github:yunbaozhou/llm-hub savings usage.csv                                    # from real usage
```

Every command takes `--json` and `--lang zh`. The scanner is also a GitHub Action that fails a
check when a retired id is found (see [`bin/README.md`](bin/README.md)):

```yaml
- uses: yunbaozhou/llm-hub@main
  with:
    fail-within-days: 30
```

Coding agents can load [`skills/llm-hub/SKILL.md`](skills/llm-hub/SKILL.md), which tells them
when to look here: before writing a model id, when choosing a model, when estimating cost.
Or paste this into your own repository's `AGENTS.md` or `CLAUDE.md`:

```md
## Model ids
- Before writing or changing a model id, run `npx -y github:yunbaozhou/llm-hub check <id>`.
  Do not use an id it reports as deprecated or retired; use the replacement it names.
- To choose a model, run `npx -y github:yunbaozhou/llm-hub decide --task "<what the code does>"`
  and keep the reasons it prints in the commit message.
```

**Data files (no dependencies).** The whole catalog is one JSON file published with the site,
refreshed daily, no key required:

```text
https://yunbaozhou.github.io/llm-hub/api/catalog.json          every model, evidence, prices, lifecycle, roles and rule texts
https://yunbaozhou.github.io/llm-hub/api/models/{api-id}.json  one model
https://yunbaozhou.github.io/llm-hub/api/lifecycle.json        retirement calendar
https://yunbaozhou.github.io/llm-hub/api/check/{api-id}.json   worked out ahead of time: is this id safe to call, what replaces it, what the move changes
https://yunbaozhou.github.io/llm-hub/api/decide/{strength}.json  worked out ahead of time: the pick under quality, balanced and budget
https://yunbaozhou.github.io/llm-hub/api/team.json             worked out ahead of time: a model per agent role
https://yunbaozhou.github.io/llm-hub/api/changes.json          what changed: models added, removed, deprecated, repriced
https://yunbaozhou.github.io/llm-hub/feed.xml                  the same changes as an Atom feed
https://yunbaozhou.github.io/llm-hub/static/engine.js          the decision engine; with the catalog it reproduces every answer offline
```

**MCP.**

Without installing anything, over stdio, reading the published catalog:

```json
{
  "mcpServers": {
    "llm-hub": { "command": "npx", "args": ["-y", "github:yunbaozhou/llm-hub", "mcp"] }
  }
}
```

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
| `decide_model` | One answer: the model, the rule, the reasons, alternatives and cross-provider fallbacks |
| `route_models` | Order your own set of models: which to call first and the fallback order; never picks outside the list; `export` returns it as gateway configuration |
| `plan_agent_team` | A model for each role of a multi-agent team, returned as a routing table; can be limited to the models you have |
| `estimate_cost` | Monthly cost of one workload on every model |
| `check_model` | Whether a model id is still valid, when it retires, what replaces it and what the move changes |
| `list_lifecycle` | The retirement calendar |
| `recommend_models` | Rank models for a task or a set of strengths, within hard constraints on context, modalities, open weights and price |
| `get_model` | One model's full profile; `model` accepts an API model id |
| `compare_models` | Two to four models side by side, with a strength matrix |
| `search_models` | Find models by name, API id, provider or strength |
| `list_strengths` | Strength dimensions, evidence bases and benchmarks |
| `list_changes` | Recent catalog changes |
| `review_models` | For the model ids you rely on: what needs action, what changed since a date, and whether a later or cheaper model that is no weaker exists |
| `estimate_savings` | From real usage per model: the cost after moving to a model that is no weaker on record (npx server only) |

Every tool is read-only and accepts `lang` (`en` or `zh`). The npx server lacks
`recommend_models` and `compare_models`. The server also exposes the
resources `llmhub://strengths` and `llmhub://models/{model}` and the prompt `choose_model`.

## REST API

```sh
# Which model fits this task?
curl "http://127.0.0.1:8000/v1/decisions?task=refactor%20a%20large%20codebase&priority=balanced"

# Of the models I have, which first and which as fallbacks?
curl "http://127.0.0.1:8000/v1/routes?models=claude-sonnet-5-6,gpt-6.2-sol,gemini-helium&strength=coding"

# How should a four-role team be staffed?
curl "http://127.0.0.1:8000/v1/teams?roles=planner,coder,reviewer,extractor"

# How long can I keep using this model?
curl "http://127.0.0.1:8000/v1/check?model=gpt-4.1"

# What is this model good at? Look it up by API model id.
curl "http://127.0.0.1:8000/v1/models/claude-opus-5-6/profile"

# How do two candidates differ?
curl "http://127.0.0.1:8000/v1/comparisons?models=gpt-6.2-sol,grok-4.7"
```

| Endpoint | Use |
| --- | --- |
| `GET /v1/decisions` | One answer. `priority` is `quality`, `balanced` or `budget`; a workload is optional |
| `GET /v1/routes` | Order your own models: `primary`, `fallbacks`, `excluded` and a `routing` block; `export=litellm` (or `openrouter`, `vercel`, `portkey`, `langchain`, `pydantic-ai`) adds configuration to paste |
| `GET /v1/teams` | A model per role, with a `routing` table; `models` limits the pool |
| `GET /v1/costs` | Monthly cost of a workload on every model |
| `GET /v1/check`, `/v1/lifecycle` | Check a model id, with a `migration` brief of what moving changes; the retirement calendar |
| `GET /v1/catalog` | The whole catalog, identical to the data file |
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
- **Change history**: every build compares the new catalog with the published one and records
  what differs (models added or removed, status, retirement dates, replacements, prices, context
  windows) in `api/changes.json`, the Atom feed and the [changes page](https://yunbaozhou.github.io/llm-hub/changes/).
- **Maintenance runbook**: the full procedure for adding new models, handling retirements and re-verifying records is in [`ops/data-maintenance.md`](ops/data-maintenance.md); any coding agent or person can follow it, and `scripts/maintenance_gate.py` guards the push.
- **Independent measurements**: a GitHub Actions job downloads Epoch AI's open benchmark data and Arena's open leaderboard dataset every day, matches it to catalog models, commits the result and republishes the site. Only data whose licence allows redistribution is included.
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
| `LLM_HUB_REQUIRE_API_KEY` | Require a subscription key on `/v1` and `/mcp` (`X-API-Key`, or `Authorization: Bearer`). Unset: required in production, open elsewhere |
| `LLM_HUB_SUBSCRIPTION_PRICE`, `LLM_HUB_SUBSCRIPTION_CONTACT` | What `/pricing` shows: the price of a year and where to buy it |
| `LLM_HUB_WEB_RATE_LIMIT_PER_MINUTE` | Limit on the pages' own queries, per visitor address |
| `LLM_HUB_BOOTSTRAP_API_KEY` | Initial read-only API key |
| `LLM_HUB_MCP_ALLOWED_HOSTS` | Hostnames allowed to reach `/mcp`, as a JSON list. Set this for public deployments |
| `LLM_HUB_ADMIN_API_KEY` | Separate key for the [maintenance console](http://127.0.0.1:8000/admin) |
| `LLM_HUB_CURSOR_SECRET` | Signs pagination cursors |

In production, set `LLM_HUB_ENVIRONMENT=production`, use a random cursor secret and replace
development credentials. Never commit secrets.

### Looking after a model setup

- **`brief`** (page: `/watch`, API: `GET /v1/briefing`, MCP: `review_models`) takes the ids you
  use and reports only what concerns them: deprecations and retirements with dates and
  replacements, recorded changes to price and status since a date, a later model from the
  same provider that scores higher at about the same price, a model that scores at least as
  high for a fifth less, and new models from the providers you use.
- **`doctor`** tests the models from your machine with your own key: reachable, time to first
  token, tool calls. It prints the requests and the estimated cost and sends nothing without
  `--run`; the key is read from an environment variable and never printed or saved. Models
  that share one address are flagged, and `route --health` uses the report.
- **`route`** says where the rule alone would put each model and what moved it (a fallback
  changes provider, and endpoint when you say which models share one), and shows the order
  under each priority.
- **`savings`** reads a usage export and prices the same work on a model that is no weaker on
  record. It compares evidence and list prices; whether the candidate does your work as well
  is for you to test.

`doctor` and `savings` run entirely on your machine.

### Pages free, API and MCP by annual subscription

Run as a service, the catalog stays on the server: a page posts its form to the service and
gets back only the answer it shows, and `/v1` and `/mcp` ask for a subscription key. There is
one plan, a year of access; payment is taken outside the service and recorded with
`llm-hub subscription create|renew|cancel|new-key|list` or the admin API.

```bash
cp deploy/.env.example deploy/.env    # domain, secrets, price, contact
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Clients send `X-API-Key`; the command line and the npx MCP server read `LLM_HUB_API_URL` and
`LLM_HUB_API_KEY`. The operator guide, including how to turn the static site into redirects
and what this does not protect, is [docs/subscription-service.md](docs/subscription-service.md).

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
