"""Model Context Protocol server: lets agents ask what each model is good at.

The same tools are served two ways:

- Streamable HTTP at ``/mcp`` on the running web service.
- stdio via ``llm-hub mcp`` for local agent clients.

Every tool is read-only and returns the same JSON the REST API returns.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from llm_hub.api.security import hash_api_key, rate_limiter
from llm_hub.catalog.intel import MAX_COMPARE, IntelService
from llm_hub.catalog.service import (
    CatalogService,
    validate_modalities,
    validate_offering_features,
)
from llm_hub.config import get_settings
from llm_hub.database import SessionLocal
from llm_hub.domain.strengths import DIMENSIONS, validate_dimensions
from llm_hub.models import ApiKey

Lang = Annotated[Literal["en", "zh"], Field(description="Language of labels and summaries.")]
READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

INSTRUCTIONS = f"""LLM Hub tells you what each large language model is good at, with evidence.

Use it to pick a model for a task, to look up the exact API model id, context window and
price of a model, or to compare candidates.

Every strength carries a basis: "benchmark" (a published score), "provider_declared"
(the vendor's own documentation) or "rule_derived" (follows from verified specs).
Each record also carries freshness.state: treat "stale" records as historical.

Typical flow: recommend_models -> get_model for the finalists -> compare_models.
Strength ids: {", ".join(DIMENSIONS)}."""


def build_mcp() -> FastMCP:
    settings = get_settings()
    hosts = settings.mcp_allowed_hosts
    server = FastMCP(
        "LLM Hub",
        instructions=INSTRUCTIONS,
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=bool(hosts),
            allowed_hosts=hosts,
            allowed_origins=[f"https://{host}" for host in hosts]
            + [f"http://{host}" for host in hosts],
        ),
    )

    @server.tool(title="List strength dimensions", annotations=READ_ONLY)
    def list_strengths(lang: Lang = "en") -> dict[str, Any]:
        """List every strength dimension, evidence basis and benchmark used in the catalog,
        with how many models evidence each dimension. Call this first if you are unsure
        which strength ids to pass to recommend_models."""
        with SessionLocal() as session:
            return _json(IntelService(session).strengths_index(lang))

    @server.tool(title="Recommend models for a task", annotations=READ_ONLY)
    def recommend_models(
        task: Annotated[
            str | None,
            Field(description="Plain description of the job, e.g. 'refactor a large codebase'."),
        ] = None,
        strengths: Annotated[
            list[str] | None, Field(description="Strength ids the model must evidence.")
        ] = None,
        provider: Annotated[str | None, Field(description="Provider slug, e.g. 'openai'.")] = None,
        min_context: Annotated[
            int | None, Field(description="Minimum context window in tokens.")
        ] = None,
        input_modalities: Annotated[
            list[str] | None, Field(description="Required inputs: text, image, audio, video, file.")
        ] = None,
        features: Annotated[
            list[str] | None,
            Field(description="Required API features, e.g. tool_calling, structured_output."),
        ] = None,
        open_weights: Annotated[
            bool | None, Field(description="True to keep only models with published weights.")
        ] = None,
        max_input_price_usd: Annotated[
            float | None, Field(description="Ceiling in USD per 1M input tokens (first tier).")
        ] = None,
        include_stale: Annotated[
            bool, Field(description="Also consider records not verified in the last year.")
        ] = False,
        limit: Annotated[int, Field(ge=1, le=20)] = 5,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Rank models for a task by evidenced strengths, within optional hard constraints.

        Give `task`, `strengths`, or both. Free text is mapped to strengths by fixed
        keywords (see query.interpreted_from_task in the result). Results are ordered by
        how many requested strengths have evidence and how strong that evidence is; the
        `method` field states the rule. Each result lists the matching evidence with
        source links, the API model id, limits and price."""
        try:
            wanted = validate_dimensions(strengths or [])
            modalities = validate_modalities(input_modalities or [])
            wanted_features = validate_offering_features(features or [])
        except ValueError as exc:
            return {"error": str(exc)}
        with SessionLocal() as session:
            return _json(
                IntelService(session).recommend(
                    strengths=wanted,
                    task=task,
                    provider=provider,
                    min_context=min_context,
                    input_modalities=modalities,
                    features=wanted_features,
                    open_weights=open_weights,
                    max_input_price=max_input_price_usd,
                    include_stale=include_stale,
                    limit=limit,
                    lang=lang,
                )
            )

    @server.tool(title="Get a model profile", annotations=READ_ONLY)
    def get_model(
        model: Annotated[
            str, Field(description="API model id (e.g. 'claude-opus-5-6'), slug or catalog id.")
        ],
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Return one model's full profile: strengths with basis and evidence links,
        benchmark results, API model ids per channel, context and output limits,
        modalities, features, price tiers, licensing and data freshness."""
        with SessionLocal() as session:
            profile = IntelService(session).profile(model, lang)
        if not profile:
            return {"error": f"No model matches '{model}'. Try search_models."}
        return _json(profile)

    @server.tool(title="Compare models", annotations=READ_ONLY)
    def compare_models(
        models: Annotated[
            list[str],
            Field(description=f"Two to {MAX_COMPARE} API model ids, slugs or catalog ids."),
        ],
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Compare models side by side: full profiles plus a strength matrix showing,
        per dimension, each model's strongest evidence or null when it has none."""
        if not 2 <= len(models) <= MAX_COMPARE:
            return {"error": f"Provide between 2 and {MAX_COMPARE} models."}
        with SessionLocal() as session:
            return _json(IntelService(session).compare(models, lang))

    @server.tool(title="Search models", annotations=READ_ONLY)
    def search_models(
        query: Annotated[
            str | None, Field(description="Part of a model name or API model id.")
        ] = None,
        provider: Annotated[str | None, Field(description="Provider slug.")] = None,
        strength: Annotated[
            str | None, Field(description="Keep models with this strength.")
        ] = None,
        include_stale: bool = True,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Find models by name, API model id, provider or strength. Returns compact cards,
        most recently released or verified first."""
        if strength and strength not in DIMENSIONS:
            return {"error": f"Unknown strength '{strength}'. Call list_strengths."}
        with SessionLocal() as session:
            cards = IntelService(session).search(
                q=query,
                provider=provider,
                strength=strength,
                include_stale=include_stale,
                limit=limit,
                lang=lang,
            )
        return _json({"data": cards})

    @server.tool(title="List catalog changes", annotations=READ_ONLY)
    def list_changes(
        since: Annotated[
            str | None, Field(description="ISO 8601 timestamp; only later changes are returned.")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        """List recent catalog changes (new models, lifecycle changes, corrections),
        newest first. Use it to keep a cached model list up to date."""
        try:
            moment = datetime.fromisoformat(since) if since else None
        except ValueError:
            return {"error": "since must be an ISO 8601 timestamp."}
        with SessionLocal() as session:
            return _json(CatalogService(session).changes(moment, None, limit, None))

    @server.resource("llmhub://strengths", title="Strength taxonomy", mime_type="application/json")
    def strengths_resource() -> dict[str, Any]:
        """The strength dimensions, evidence bases and benchmarks used by LLM Hub."""
        with SessionLocal() as session:
            return _json(IntelService(session).strengths_index("en"))

    @server.resource("llmhub://models/{model}", title="Model profile", mime_type="application/json")
    def model_resource(model: str) -> dict[str, Any]:
        """One model's profile, addressed by API model id or slug."""
        with SessionLocal() as session:
            profile = IntelService(session).profile(model, "en")
        return _json(profile or {"error": f"No model matches '{model}'."})

    @server.prompt(title="Choose a model")
    def choose_model(task: str, constraints: str = "") -> str:
        """Guide a model choice for a task using the LLM Hub tools."""
        extra = f" Hard constraints: {constraints}." if constraints else ""
        return (
            f"I need to choose a large language model for this task: {task}.{extra}\n"
            "Use recommend_models to shortlist candidates, get_model to check the finalists, "
            "and compare_models before deciding. For every claim you rely on, say whether its "
            "basis is a benchmark, a vendor statement or derived from specs, cite the evidence "
            "link, and flag any record whose freshness state is stale."
        )

    return server


def _json(value: Any) -> dict[str, Any]:
    encoded: dict[str, Any] = jsonable_encoder(value)
    return encoded


class McpMount:
    """ASGI entry point for ``/mcp`` that applies the catalog's key and rate rules.

    The wrapped application is created for each process lifespan because an MCP
    session manager can only be started once.
    """

    def __init__(self) -> None:
        self.app: ASGIApp | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        if self.app is None:
            await _error(scope, receive, send, 503, "MCP server is not running.")
            return
        headers = {key.decode().lower(): value.decode() for key, value in scope["headers"]}
        settings = get_settings()
        identity = scope["client"][0] if scope.get("client") else "unknown"
        limit = settings.rate_limit_per_minute
        if settings.require_api_key:
            raw_key = headers.get("x-api-key") or headers.get("authorization", "").removeprefix(
                "Bearer "
            )
            with SessionLocal() as session:
                key = (
                    session.scalar(
                        select(ApiKey).where(
                            ApiKey.key_hash == hash_api_key(raw_key), ApiKey.is_active.is_(True)
                        )
                    )
                    if raw_key
                    else None
                )
            if key is None:
                await _error(scope, receive, send, 401, "A valid API key is required.")
                return
            identity, limit = key.id, key.requests_per_minute
        try:
            rate_limiter.check(f"mcp:{identity}", limit)
        except Exception:  # noqa: BLE001 - the limiter raises an HTTPException
            await _error(scope, receive, send, 429, "Rate limit exceeded.")
            return
        await self.app(scope, receive, send)


async def _error(scope: Scope, receive: Receive, send: Send, status: int, message: str) -> None:
    response = JSONResponse(
        {"jsonrpc": "2.0", "error": {"code": -32000, "message": message}, "id": None},
        status_code=status,
    )
    await response(scope, receive, send)


class McpPathAlias:
    """Serve ``/mcp`` without a redirect, since many MCP clients do not follow one."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self.app(scope, receive, send)
