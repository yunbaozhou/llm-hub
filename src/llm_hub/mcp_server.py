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
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from llm_hub import subscriptions
from llm_hub.api.security import rate_limiter
from llm_hub.catalog import engine
from llm_hub.catalog.intel import (
    MAX_COMPARE,
    IntelService,
    export_for_route,
    export_for_team,
    localize_check,
    localize_decision,
    localize_review,
    localize_route,
    routing_table,
)
from llm_hub.catalog.service import (
    CatalogService,
    validate_modalities,
    validate_offering_features,
)
from llm_hub.config import get_settings
from llm_hub.database import SessionLocal
from llm_hub.domain.strengths import (
    AGENT_ROLES,
    DIMENSIONS,
    interpret_task,
    validate_dimensions,
)

Lang = Annotated[Literal["en", "zh"], Field(description="Language of labels and summaries.")]
READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

INSTRUCTIONS = f"""LLM Hub decides which large language model to use, with evidence.

- decide_model: one model for a task, chosen from the whole catalog, with fallbacks.
- route_models: you already have a fixed set of models; get which to call first and the
  order to fall back in. Never picks outside your list.
- plan_agent_team: a model per role of a multi-agent system (pass `models` to use only
  the ones you have).
- check_model: before calling a model id you were given, is it still valid?
- estimate_cost: what a workload costs on each model.
- recommend_models, get_model, compare_models, search_models: browse and look up.

Every strength carries a basis: "benchmark" (top third of current models on an independent
measurement), "provider_declared" (the vendor's own documentation) or "rule_derived"
(follows from verified specs). Every decision returns the rule and reasons that produced it.
Each record also carries freshness.state: treat "stale" records as historical.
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

    @server.tool(title="Decide: one model for a task", annotations=READ_ONLY)
    def decide_model(
        task: Annotated[str | None, Field(description="Plain description of the job.")] = None,
        strengths: Annotated[
            list[str] | None, Field(description="Strength ids the model must evidence.")
        ] = None,
        priority: Annotated[
            Literal["quality", "balanced", "budget"],
            Field(
                description="quality: strongest evidence. balanced: cheapest among the "
                "strongest. budget: cheapest that meets every requirement."
            ),
        ] = "balanced",
        provider: Annotated[str | None, Field(description="Provider slug.")] = None,
        min_context: Annotated[int | None, Field(description="Minimum context tokens.")] = None,
        open_weights: Annotated[bool | None, Field(description="Require open weights.")] = None,
        input_tokens: Annotated[
            int | None, Field(description="Input tokens per request, to price the workload.")
        ] = None,
        output_tokens: Annotated[
            int | None, Field(description="Output tokens per request.")
        ] = None,
        requests_per_month: Annotated[int | None, Field(description="Requests per month.")] = None,
        max_monthly_usd: Annotated[
            float | None,
            Field(description="Budget: leave out models costing more than this per month."),
        ] = None,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Make the call: return ONE model for the task, the rule that chose it, a cheaper
        and a stronger alternative when they exist, and a fallback chain from other
        providers. Use this when you want an answer; use recommend_models for a ranked list."""
        try:
            wanted = validate_dimensions(strengths or [])
        except ValueError as exc:
            return {"error": str(exc)}
        interpreted = interpret_task(task) if task else []
        wanted = list(dict.fromkeys([*wanted, *interpreted]))
        workload = None
        if input_tokens is not None or output_tokens is not None or requests_per_month is not None:
            workload = {
                "input_tokens": input_tokens if input_tokens is not None else 3000,
                "output_tokens": output_tokens if output_tokens is not None else 1000,
                "requests": requests_per_month or 1000,
                "cached_fraction": 0,
            }
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        decision = engine.decide(
            document["models"],
            wanted,
            document["today"],
            priority,
            {
                "provider": provider,
                "min_context": min_context,
                "open_weights": open_weights,
                "max_monthly_usd": max_monthly_usd,
            },
            workload,
        )
        return _json({"interpreted_from_task": interpreted, **localize_decision(decision, lang)})

    @server.tool(title="Order your own models: primary and fallbacks", annotations=READ_ONLY)
    def route_models(
        models: Annotated[
            list[str],
            Field(
                min_length=1,
                max_length=50,
                description="Ids of the models you can call, in any spelling: API id, "
                "gateway id such as 'anthropic/claude-sonnet-5-6', or name.",
            ),
        ],
        task: Annotated[str | None, Field(description="Plain description of the job.")] = None,
        strengths: Annotated[
            list[str] | None, Field(description="Strength ids the work needs.")
        ] = None,
        priority: Annotated[
            Literal["quality", "balanced", "budget"],
            Field(
                description="quality: strongest evidence first. balanced: cheapest of the "
                "top tier first. budget: cheapest first."
            ),
        ] = "balanced",
        min_context: Annotated[
            int | None, Field(description="Hard requirement: minimum context tokens.")
        ] = None,
        needs_image_input: Annotated[
            bool, Field(description="Hard requirement: must accept images.")
        ] = False,
        input_tokens: Annotated[
            int | None, Field(description="Input tokens per request, to price the workload.")
        ] = None,
        output_tokens: Annotated[
            int | None, Field(description="Output tokens per request.")
        ] = None,
        requests_per_month: Annotated[int | None, Field(description="Requests per month.")] = None,
        max_monthly_usd: Annotated[
            float | None,
            Field(description="Budget: exclude models costing more than this per month."),
        ] = None,
        diversify: Annotated[
            bool,
            Field(description="Make each fallback step change provider while one is left."),
        ] = True,
        endpoints: Annotated[
            dict[str, list[str]] | None,
            Field(
                description="Which address the models are called through: a label mapped to "
                "the ids behind it, e.g. {\"gateway\": [\"gpt-6.2-sol\", \"glm-5.3\"]}. Give "
                "it when several models share one gateway or base URL: a fallback behind the "
                "same endpoint does not survive that endpoint failing."
            ),
        ] = None,
        unreachable: Annotated[
            list[str] | None,
            Field(description="Ids that did not answer when you tested them: left out."),
        ] = None,
        export: Annotated[
            Literal["litellm", "openrouter", "vercel", "portkey", "langchain", "pydantic-ai"]
            | None,
            Field(description="Also return ready-to-paste configuration for this gateway or SDK."),
        ] = None,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Use this when the set of models is already fixed (the keys you hold, what your
        gateway exposes, what your organisation approved) and you need to know which to call
        first and which to fall back to. Returns `primary`, ordered `fallbacks` with the
        reason for each position (`rank` is the place by the rule alone; `placement` says
        what moved a step), `orders` (the same models under quality, balanced and budget),
        `excluded` (unknown ids, retired models, models failing a hard requirement), warnings
        such as a single provider or a single endpoint, and a `routing` block that echoes
        your own ids. It never picks a model outside the list; use decide_model
        to choose from the whole catalog."""
        try:
            wanted = validate_dimensions(strengths or [])
        except ValueError as exc:
            return {"error": str(exc)}
        interpreted = interpret_task(task) if task else []
        wanted = list(dict.fromkeys([*wanted, *interpreted]))
        workload = None
        if input_tokens is not None or output_tokens is not None or requests_per_month is not None:
            workload = {
                "input_tokens": input_tokens if input_tokens is not None else 3000,
                "output_tokens": output_tokens if output_tokens is not None else 1000,
                "requests": requests_per_month or 1000,
                "cached_fraction": 0,
            }
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        route = engine.route(
            document["models"],
            models,
            wanted,
            document["today"],
            priority,
            {
                "min_context": min_context,
                "inputs": ["image"] if needs_image_input else [],
                "max_monthly_usd": max_monthly_usd,
            },
            workload,
            diversify,
            {name: label for label, names in (endpoints or {}).items() for name in names},
            {name: {"ok": False} for name in unreachable or []},
        )
        response = {"interpreted_from_task": interpreted, **localize_route(route, lang)}
        if export:
            response["export"] = export_for_route(route, export, lang)
        return _json(response)

    @server.tool(title="Review the models you use", annotations=READ_ONLY)
    def review_models(
        models: Annotated[
            list[str],
            Field(
                min_length=1,
                max_length=100,
                description="Ids of the models in use, in any spelling.",
            ),
        ],
        since: Annotated[
            str | None,
            Field(description="Only changes on or after this date (YYYY-MM-DD)."),
        ] = None,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Use this to keep a model configuration healthy: pass every model id the user or
        agent relies on and get, for those models only, which are deprecated or retired and
        when, what changed on their records since `since` (price, status, retirement date,
        replacement), whether the same provider has a later, stronger model at about the same
        price, whether an equally strong model costs a fifth less, and what the providers in
        use released. `attention` is true when something needs action. Run it periodically,
        passing the date of the previous run as `since`."""
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        result = engine.review(
            document["models"], models, document["today"], document["changes"], since
        )
        return _json(localize_review(result, lang))

    @server.tool(title="Price a workload", annotations=READ_ONLY)
    def estimate_cost(
        input_tokens: Annotated[int, Field(ge=0, description="Input tokens per request.")],
        output_tokens: Annotated[int, Field(ge=0, description="Output tokens per request.")],
        requests_per_month: Annotated[int, Field(ge=1)] = 1000,
        cached_fraction: Annotated[float, Field(ge=0, le=1)] = 0,
        models: Annotated[
            list[str] | None,
            Field(description="Only these model ids; all priced models if omitted."),
        ] = None,
        strengths: Annotated[list[str] | None, Field(description="Keep models with these.")] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 15,
    ) -> dict[str, Any]:
        """Monthly cost of a workload on current models, cheapest first, using the price
        tier that applies to the request size and date. Costs in other currencies are also
        given in USD at a fixed reference rate."""
        try:
            wanted = validate_dimensions(strengths or [])
        except ValueError as exc:
            return {"error": str(exc)}
        workload = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "requests": requests_per_month,
            "cached_fraction": cached_fraction,
        }
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        if models:
            rows = []
            for identifier in models:
                found = engine.resolve(document["models"], identifier)
                cost = engine.estimate_cost(found, workload, document["today"]) if found else None
                summary = engine.brief(found) if found else {}
                rows.append({"query": identifier, **summary, "cost": cost})
            return _json({"workload": workload, "data": rows})
        table = engine.cost_table(document["models"], workload, document["today"], wanted)
        data = [{**engine.brief(row["model"]), "cost": row["cost"]} for row in table[:limit]]
        return _json({"workload": workload, "total": len(table), "data": data})

    @server.tool(title="Assign models to agent roles", annotations=READ_ONLY)
    def plan_agent_team(
        roles: Annotated[
            list[str] | None,
            Field(description=f"Role ids; all when omitted. One of: {', '.join(AGENT_ROLES)}."),
        ] = None,
        priority: Annotated[
            Literal["quality", "balanced", "budget"] | None,
            Field(description="Override every role's default priority."),
        ] = None,
        provider: Annotated[str | None, Field(description="Keep the team on one provider.")] = None,
        open_weights: Annotated[bool | None, Field(description="Require open weights.")] = None,
        models: Annotated[
            list[str] | None,
            Field(description="Only choose among these model ids: the ones you can call."),
        ] = None,
        export_litellm: Annotated[
            bool, Field(description="Also return the team as one LiteLLM proxy config.")
        ] = False,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """For a multi-agent system: pick a model per role (planner, coder, researcher,
        reviewer, vision, writer, extractor, summarizer) so expensive models go only where
        the role needs them. Returns each decision with its rule and a `routing` table of
        role -> model with fallbacks from other providers. Pass `models` to staff the team
        only from the models you have."""
        wanted_roles = roles or list(AGENT_ROLES)
        unknown = sorted(set(wanted_roles) - AGENT_ROLES.keys())
        if unknown:
            return {"error": f"Unknown role: {', '.join(unknown)}"}
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        selected = [role for role in document["roles"] if role["id"] in wanted_roles]
        only = engine.resolve_slugs(document["models"], models) if models else None
        plan = engine.plan_team(
            document["models"],
            selected,
            document["today"],
            {"provider": provider, "open_weights": open_weights, "only": only},
            None,
            priority,
        )
        decisions = [
            {"role": item["role"], **localize_decision(item["decision"], lang)} for item in plan
        ]
        response = {"roles": decisions, "routing": routing_table(plan)}
        if export_litellm:
            response["export"] = export_for_team(plan, "litellm", lang)
        return _json(response)

    @server.tool(title="Check a model id", annotations=READ_ONLY)
    def check_model(
        model: Annotated[str, Field(description="Any model id, alias or name, e.g. 'gpt-4.1'.")],
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Before calling a model, check whether its id is current, deprecated or retired,
        when it retires, which replacement the provider names, and what to use instead."""
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        result = engine.check(document["models"], model, document["today"])
        return _json(localize_check(result, lang))

    @server.tool(title="List deprecations and retirements", annotations=READ_ONLY)
    def list_lifecycle() -> dict[str, Any]:
        """Deprecated and retired models with dates and named replacements; upcoming
        retirements first. Use it to audit a model list for ids about to stop working."""
        with SessionLocal() as session:
            document = IntelService(session).catalog()
        rows = engine.lifecycle_calendar(document["models"], document["today"])
        return _json({"today": document["today"], "data": rows})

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
        if settings.api_key_required:
            raw_key = headers.get("x-api-key") or headers.get("authorization", "").removeprefix(
                "Bearer "
            )
            with SessionLocal() as session:
                key, reason = subscriptions.authenticate(session, raw_key.strip() or None)
                if reason:
                    status, message = subscriptions.refusal(key, reason)
                    await _error(scope, receive, send, status, message)
                    return
                assert key is not None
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
