# LLM Hub

Product requirements are defined in `docs/product-requirements.md`. The manual
fallback policy in `docs/manual-maintenance-addendum.md` supersedes the earlier
statements that prohibited all manual record maintenance.

LLM Hub is a traceable catalog of large-language-model releases. It normalizes provider names, model families, concrete versions, API identifiers, capabilities, lifecycle states, official evidence, and change history for human and machine consumers.

The bootstrap catalog covers 25 globally influential providers across North America, Europe, China, South Korea, Israel, and the United Arab Emirates. It includes major historical and current model versions from OpenAI, Anthropic, Google, Meta, Microsoft, Amazon, Mistral AI, Cohere, Alibaba Cloud, DeepSeek, xAI, AI21 Labs, NVIDIA, Baidu, Zhipu AI, Tencent, ByteDance, Moonshot AI, MiniMax, IBM, Databricks, Writer, Technology Innovation Institute, LG AI Research, and Upstage. Bootstrap facts carry an explicit `2025-05-08` verification timestamp. Scheduled jobs monitor every registered official page and retain immutable snapshots. Configure provider API keys to publish new IDs from supported structured model-list APIs; document-only sources are monitored without guessing facts from prose.

## Product Surface

- Responsive catalog for desktop, tablet, and mobile
- Keyword search plus provider, lifecycle, capability, date, and sort filters
- Model detail view with API IDs, lifecycle, official sources, and field evidence
- Versioned read-only API with signed seek cursors and stable error envelopes
- Immutable snapshots, record and batch validation, quarantine, idempotent events, and atomic publishing
- Optional API-key authentication, fixed-window rate limiting, registered-domain checks, and private-address blocking
- Protected manual-fallback console for audited create, edit, invalidate, restore, and delete operations

## Local Development

Python 3.12 or newer and `uv` are recommended.

```powershell
uv sync --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
uv run llm-hub import-airelease docs/aireleasetracker/raw/2026-10-20
uv run uvicorn llm_hub.main:app --reload
```

Open `http://127.0.0.1:8000`. API documentation is at `http://127.0.0.1:8000/docs/api`.

The maintenance console is available at `http://127.0.0.1:8000/admin`. Set
`LLM_HUB_ADMIN_API_KEY` before using it. The key is independent from public API
keys and is kept only in the browser tab session.

Run quality checks with:

```powershell
uv run pytest
uv run ruff check .
uv run mypy src
```

## Docker Deployment

Copy `.env.example` to `.env`, replace secrets, then run:

```powershell
docker compose up --build
```

This starts a local full stack with PostgreSQL, Redis, the API, a Celery worker, and the scheduler. Production deployments must set `LLM_HUB_ENVIRONMENT=production`, use a random `LLM_HUB_CURSOR_SECRET`, store credentials outside Compose, and configure API authentication at the service or gateway boundary. Enabling `LLM_HUB_REQUIRE_API_KEY` protects every `/v1` request, including requests made by the browser catalog.

Provider keys are supplied as one JSON object:

```text
LLM_HUB_PROVIDER_API_KEYS={"openai":"...","mistral-ai":"...","deepseek":"...","xai":"..."}
```

Keys are never included in snapshots or API responses.

## API

The stable v1 surface includes:

```text
GET /v1/providers
GET /v1/channels
GET /v1/model-families
GET /v1/model-versions
GET /v1/model-versions/{id}
GET /v1/offerings
GET /v1/changes
```

Example:

```text
GET /v1/model-versions?provider=openai&offering_feature=tool_calling&sort=-release_date&limit=10
```

Model dimensions are intentionally separate:

- `model_type` identifies generative, embedding, reranker, moderation, image, or audio models.
- `input_modalities` and `output_modalities` describe data flow independently.
- `capabilities` contains evidence-backed intrinsic model capabilities such as reasoning.
- each offering contains evidence-backed channel `features`, such as tool calling or structured output.
- `limits` contains numeric context and output limits; `distribution` contains weight access and license data.
- `parameters` contains total and active parameter counts when a single value is available.
- each offering may contain temporal, tiered `pricing` with fixed-precision token rates.

Each capability and offering feature includes its support status, evidence basis, official URL, and verification time. An absent assessment means unknown, not unsupported. Query parameters use controlled identifiers and reject unknown values.

The capability schema was reset before production use. Development databases created with the earlier flat capability arrays must be recreated before starting this revision; no data migration is provided.

When authentication is enabled, send `X-API-Key`. See the generated OpenAPI document for schemas, filters, and validation errors.

## Data Integrity

Only registered HTTPS sources are fetched. Official connector facts link to official evidence;
records imported from AI Release Tracker are explicitly labeled as third-party catalog evidence.
Empty or abnormally reduced batches are quarantined and cannot replace published data. Missing
information remains `null`; a single missing fetch never marks a model as retired. The local
filesystem snapshot adapter is intentionally replaceable with an S3-compatible implementation at
the same pipeline boundary.

