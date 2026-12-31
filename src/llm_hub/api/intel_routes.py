"""Strength-aware endpoints: what each model is good at, and which one to pick."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from llm_hub.api.intel_schemas import (
    Comparison,
    ModelCardList,
    ModelProfile,
    RecommendationList,
    StrengthIndex,
)
from llm_hub.api.routes import _csv, throttle
from llm_hub.api.security import require_api_key
from llm_hub.catalog import engine, exporters
from llm_hub.catalog.intel import (
    MAX_COMPARE,
    IntelService,
    export_for_route,
    export_for_team,
    localize_check,
    localize_cost,
    localize_decision,
    localize_review,
    localize_route,
    routing_table,
)
from llm_hub.catalog.service import validate_modalities, validate_offering_features
from llm_hub import watchlists
from llm_hub.database import get_session
from llm_hub.domain.strengths import (
    AGENT_ROLES,
    interpret_task,
    validate_dimensions,
)

router = APIRouter(
    prefix="/v1", tags=["strengths"], dependencies=[Depends(require_api_key), Depends(throttle)]
)
Lang = Annotated[Literal["en", "zh"], Query(description="Language of labels and summaries.")]


def intel(session: Session = Depends(get_session)) -> IntelService:
    return IntelService(session)


@router.get("/strengths", response_model=StrengthIndex, summary="Strength taxonomy")
def strengths(lang: Lang = "en", service: IntelService = Depends(intel)) -> dict[str, Any]:
    """Every strength dimension, evidence basis and benchmark the catalog uses."""
    return service.strengths_index(lang)


@router.get("/models", response_model=ModelCardList, summary="Search models")
def models(
    q: str | None = Query(default=None, description="Name or API model id fragment."),
    provider: str | None = None,
    strength: str | None = Query(default=None, description="Keep models with this strength."),
    include_stale: bool = Query(
        default=True, description="Include records last verified more than a year ago."
    ),
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Compact model cards, newest first. Use `/v1/model-versions` for field-level evidence."""
    try:
        if strength:
            validate_dimensions([strength])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "data": service.search(
            q=q,
            provider=provider,
            strength=strength,
            include_stale=include_stale,
            limit=limit,
            lang=lang,
        )
    }


@router.get("/models/{model_id}/profile", response_model=ModelProfile, summary="Model profile")
def profile(
    model_id: str, lang: Lang = "en", service: IntelService = Depends(intel)
) -> dict[str, Any]:
    """One model's strengths with evidence, plus how to call it, limits and price.

    `model_id` accepts a catalog id, a slug or an API model id such as `gpt-6.2-sol`.
    """
    result = service.profile(model_id, lang)
    if not result:
        raise HTTPException(status_code=404, detail="Model not found")
    return result


@router.get(
    "/recommendations", response_model=RecommendationList, summary="Recommend models for a task"
)
def recommendations(
    strength: str | None = Query(
        default=None, description="Comma-separated strength ids from `/v1/strengths`."
    ),
    task: str | None = Query(
        default=None,
        max_length=400,
        description="Free-text task. Mapped to strengths by fixed keywords, never by a model.",
    ),
    provider: str | None = None,
    min_context: int | None = Query(default=None, ge=1),
    input_modality: str | None = Query(default=None, description="Comma-separated modalities."),
    feature: str | None = Query(default=None, description="Comma-separated API features."),
    open_weights: bool | None = None,
    max_input_price: float | None = Query(
        default=None, ge=0, description="USD per 1M input tokens on the first price tier."
    ),
    include_stale: bool = False,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Rank models by evidenced strengths. The response states the ordering method."""
    try:
        wanted = validate_dimensions(_csv(strength))
        modalities = validate_modalities(_csv(input_modality))
        features = validate_offering_features(_csv(feature))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return service.recommend(
        strengths=wanted,
        task=task,
        provider=provider,
        min_context=min_context,
        input_modalities=modalities,
        features=features,
        open_weights=open_weights,
        max_input_price=max_input_price,
        include_stale=include_stale,
        limit=limit,
        lang=lang,
    )


@router.get("/comparisons", response_model=Comparison, summary="Compare models side by side")
def comparisons(
    models: str = Query(description=f"Two to {MAX_COMPARE} comma-separated ids, slugs or API ids."),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    identifiers = _csv(models)
    if not 2 <= len(identifiers) <= MAX_COMPARE:
        raise HTTPException(
            status_code=422, detail=f"Provide between 2 and {MAX_COMPARE} models to compare."
        )
    return service.compare(identifiers, lang)


# --- Decisions: one answer instead of a list ------------------------------------

Priority = Annotated[
    Literal["quality", "balanced", "budget"],
    Query(
        description="quality: strongest evidence. balanced: cheapest among the strongest. "
        "budget: cheapest that meets every requirement."
    ),
]


def _workload(
    input_tokens: int | None, output_tokens: int | None, requests: int | None, cached: float
) -> dict[str, Any] | None:
    if input_tokens is None and output_tokens is None and requests is None:
        return None
    return {
        "input_tokens": input_tokens if input_tokens is not None else 3000,
        "output_tokens": output_tokens if output_tokens is not None else 1000,
        "requests": requests if requests is not None else 1000,
        "cached_fraction": cached,
    }


@router.get("/catalog", summary="Whole catalog as one document")
def catalog(service: IntelService = Depends(intel)) -> dict[str, Any]:
    """Every model with strengths, evidence, prices and lifecycle, plus the vocabulary
    (dimensions, roles, rule texts) the decision engine uses. Fetch once and decide offline."""
    return service.catalog()


@router.get("/decisions", summary="Decide: one model for a task")
def decisions(
    strength: str | None = Query(default=None, description="Comma-separated strength ids."),
    task: str | None = Query(default=None, max_length=400, description="Free-text task."),
    priority: Priority = "balanced",
    provider: str | None = None,
    min_context: int | None = Query(default=None, ge=1),
    input_modality: str | None = None,
    feature: str | None = None,
    open_weights: bool | None = None,
    max_input_price: float | None = Query(default=None, ge=0),
    max_monthly_usd: float | None = Query(
        default=None,
        ge=0,
        description="Budget: leave out models whose monthly cost for the workload exceeds this.",
    ),
    input_tokens: int | None = Query(default=None, ge=0, description="Input tokens per request."),
    output_tokens: int | None = Query(default=None, ge=0, description="Output tokens per request."),
    requests: int | None = Query(default=None, ge=1, description="Requests per month."),
    cached_fraction: float = Query(default=0, ge=0, le=1),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Return one pick with the rule that chose it, a cheaper and a stronger alternative
    when they exist, a fallback chain from other providers, and the workload's cost."""
    try:
        wanted = validate_dimensions(_csv(strength))
        modalities = validate_modalities(_csv(input_modality))
        features = validate_offering_features(_csv(feature))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    interpreted = interpret_task(task) if task else []
    wanted = list(dict.fromkeys([*wanted, *interpreted]))
    document = service.catalog()
    decision = engine.decide(
        document["models"],
        wanted,
        document["today"],
        priority,
        {
            "provider": provider,
            "min_context": min_context,
            "inputs": modalities,
            "features": features,
            "open_weights": open_weights,
            "max_input_price": max_input_price,
            "max_monthly_usd": max_monthly_usd,
        },
        _workload(input_tokens, output_tokens, requests, cached_fraction),
    )
    return {"task": task, "interpreted_from_task": interpreted, **localize_decision(decision, lang)}


MAX_ROUTE_MODELS = 50


def _endpoints(values: list[str] | None) -> dict[str, str]:
    """`label=id,id` pairs as a map from each id to its endpoint label."""
    found: dict[str, str] = {}
    for value in values or []:
        label, separator, names = value.partition("=")
        if not separator or not label.strip() or not names.strip():
            raise HTTPException(
                status_code=422,
                detail="An endpoint is written as label=id,id (for example gateway=a,b).",
            )
        for name in _csv(names):
            found[name] = label.strip()[:80]
    return found


@router.get("/briefing", summary="What changed for the models you use")
def briefing(
    request: Request,
    models: str | None = Query(
        default=None,
        description="Comma-separated ids of the models you use. Leave out to use the "
        "watchlist saved for your subscription.",
    ),
    since: str | None = Query(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}",
        description="Only changes on or after this date (YYYY-MM-DD), for example the last "
        "time you looked.",
    ),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """For your own models and nothing else: which are deprecated or retired and when, what
    changed on their records (price, status, retirement date, replacement), whether the same
    provider has a later model that scores higher at about the same price, whether another
    model scores at least as high for a fifth less, and what the providers you use released.
    `attention` is true when something needs action."""
    names = _csv(models)
    if not names:
        saved = watchlists.for_key(session, getattr(request.state, "api_key_id", None))
        names = list(saved.models) if saved else []
    if not names:
        raise HTTPException(
            status_code=422, detail="Name the models to review, or save a watchlist first."
        )
    if len(names) > watchlists.MAX_MODELS:
        raise HTTPException(
            status_code=422, detail=f"At most {watchlists.MAX_MODELS} models per request."
        )
    document = service.catalog()
    result = engine.review(document["models"], names, document["today"], document["changes"], since)
    return localize_review(result, lang)


@router.get("/routes", summary="Order your own models: primary and fallbacks")
def routes(
    models: str = Query(
        min_length=1,
        description="Comma-separated ids of the models you can call, in any spelling "
        "(API id, gateway id such as anthropic/claude-sonnet-5-6, or name).",
    ),
    strength: str | None = Query(default=None, description="Comma-separated strength ids."),
    task: str | None = Query(default=None, max_length=400, description="Free-text task."),
    priority: Priority = "balanced",
    min_context: int | None = Query(default=None, ge=1),
    input_modality: str | None = None,
    feature: str | None = None,
    max_input_price: float | None = Query(default=None, ge=0),
    max_monthly_usd: float | None = Query(
        default=None,
        ge=0,
        description="Budget: exclude models whose monthly cost for the workload exceeds this.",
    ),
    input_tokens: int | None = Query(default=None, ge=0, description="Input tokens per request."),
    output_tokens: int | None = Query(default=None, ge=0, description="Output tokens per request."),
    requests: int | None = Query(default=None, ge=1, description="Requests per month."),
    cached_fraction: float = Query(default=0, ge=0, le=1),
    diversify: bool = Query(
        default=True,
        description="Make each fallback step change provider while another provider is left.",
    ),
    endpoint: list[str] | None = Query(
        default=None,
        description="Which address models are called through, as `label=id,id` (repeat for "
        "each endpoint), for example `endpoint=gateway=gpt-6.2-sol,glm-5.3`. A fallback then "
        "prefers another endpoint, and models that all share one are flagged.",
    ),
    unreachable: str | None = Query(
        default=None,
        description="Comma-separated ids that did not answer when you tested them: left out.",
    ),
    export: str | None = Query(
        default=None,
        description="Also return ready-to-paste configuration for one of: "
        + ", ".join(exporters.TARGETS)
        + ".",
    ),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """You already have a set of models. Say what the work needs and get which one to call
    first and the order to fall back in. Nothing outside your list is chosen and no usable
    model is dropped; unknown ids, retired models and models that fail a hard requirement
    come back in `excluded` with the reason. `routing` echoes your own spelling of each id."""
    if export is not None and export not in exporters.TARGETS:
        raise HTTPException(status_code=422, detail=f"Unsupported export target: {export}")
    candidates = _csv(models)
    if len(candidates) > MAX_ROUTE_MODELS:
        raise HTTPException(
            status_code=422, detail=f"At most {MAX_ROUTE_MODELS} models per request."
        )
    try:
        wanted = validate_dimensions(_csv(strength))
        modalities = validate_modalities(_csv(input_modality))
        features = validate_offering_features(_csv(feature))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    interpreted = interpret_task(task) if task else []
    wanted = list(dict.fromkeys([*wanted, *interpreted]))
    document = service.catalog()
    route = engine.route(
        document["models"],
        candidates,
        wanted,
        document["today"],
        priority,
        {
            "min_context": min_context,
            "inputs": modalities,
            "features": features,
            "max_input_price": max_input_price,
            "max_monthly_usd": max_monthly_usd,
        },
        _workload(input_tokens, output_tokens, requests, cached_fraction),
        diversify,
        _endpoints(endpoint),
        {name: {"ok": False} for name in _csv(unreachable)},
    )
    response = {"task": task, "interpreted_from_task": interpreted, **localize_route(route, lang)}
    if export:
        response["export"] = export_for_route(route, export, lang)
    return response


@router.get("/costs", summary="Price a workload on every model")
def costs(
    input_tokens: int = Query(ge=0, description="Input tokens per request."),
    output_tokens: int = Query(ge=0, description="Output tokens per request."),
    requests: int = Query(default=1000, ge=1, description="Requests per month."),
    cached_fraction: float = Query(default=0, ge=0, le=1),
    strength: str | None = Query(default=None, description="Keep models with these strengths."),
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Monthly cost of the workload on each current, priced model, cheapest first. Uses the
    price tier that applies to the request size and date; notes say what was assumed."""
    try:
        wanted = validate_dimensions(_csv(strength))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    document = service.catalog()
    workload = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "requests": requests,
        "cached_fraction": cached_fraction,
    }
    rows = engine.cost_table(document["models"], workload, document["today"], wanted)
    return {
        "workload": workload,
        "reference_rates": engine.REFERENCE_RATES,
        "total": len(rows),
        "data": [
            {
                **engine.brief(row["model"]),
                "cost": localize_cost(row["cost"], lang),
                "context": row["model"]["context"],
            }
            for row in rows[:limit]
        ],
    }


@router.get("/teams", summary="Assign models to agent roles")
def teams(
    roles: str | None = Query(
        default=None, description="Comma-separated role ids; all roles when omitted."
    ),
    priority: Literal["quality", "balanced", "budget"] | None = Query(
        default=None, description="Override every role's own default priority."
    ),
    provider: str | None = None,
    open_weights: bool | None = None,
    models: str | None = Query(
        default=None,
        description="Only choose among these model ids (comma-separated): the models you "
        "can actually call. Omit to choose from the whole catalog.",
    ),
    export: Literal["litellm"] | None = Query(
        default=None,
        description="Also return the whole team as one LiteLLM proxy config.",
    ),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """For a multi-agent system: one decision per role (planner, coder, extractor...),
    each with fallbacks from other providers, plus a routing table ready to paste. Pass
    `models` to staff the team only from the models you have."""
    wanted_roles = _csv(roles) or list(AGENT_ROLES)
    unknown = sorted(set(wanted_roles) - AGENT_ROLES.keys())
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unsupported role: {', '.join(unknown)}")
    document = service.catalog()
    selected = [role for role in document["roles"] if role["id"] in wanted_roles]
    pool = _csv(models)
    only = engine.resolve_slugs(document["models"], pool) if pool else None
    plan = engine.plan_team(
        document["models"],
        selected,
        document["today"],
        {"provider": provider, "open_weights": open_weights, "only": only},
        None,
        priority,
    )
    return {
        "pool": only,
        "unresolved": [item for item in pool if engine.resolve(document["models"], item) is None],
        "roles": [
            {
                "role": item["role"],
                "label": AGENT_ROLES[item["role"]].zh
                if lang == "zh"
                else AGENT_ROLES[item["role"]].en,
                "needs": list(AGENT_ROLES[item["role"]].strengths),
                **localize_decision(item["decision"], lang),
            }
            for item in plan
        ],
        "routing": routing_table(plan),
        **({"export": export_for_team(plan, export, lang)} if export else {}),
    }


@router.get("/check", summary="Check a model id before calling it")
def check(
    model: str = Query(description="Any model id, alias or name, e.g. gpt-4.1."),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Is this id current, deprecated or retired; when does it retire; what does the provider
    say to use instead; and what the catalog would pick for the same strengths."""
    document = service.catalog()
    return localize_check(engine.check(document["models"], model, document["today"]), lang)


@router.get("/lifecycle", summary="Deprecations and retirements")
def lifecycle(service: IntelService = Depends(intel)) -> dict[str, Any]:
    """Deprecated and retired models with dates and the replacements providers name:
    upcoming retirements first, soonest at the top."""
    document = service.catalog()
    return {
        "today": document["today"],
        "data": engine.lifecycle_calendar(document["models"], document["today"]),
    }


class WatchlistWrite(BaseModel):
    models: list[str] = Field(min_length=1, max_length=watchlists.MAX_MODELS)
    webhook_url: str | None = Field(default=None, max_length=500)
    email: bool = False
    lang: Lang = "en"


def _subscriber(request: Request, session: Session) -> Any:
    owner = watchlists.subscription_of(session, getattr(request.state, "api_key_id", None))
    if owner is None:
        raise HTTPException(
            status_code=403, detail="A watchlist belongs to a subscription: call with its key."
        )
    return owner


@router.get("/watchlist", summary="The models you asked to be told about")
def read_watchlist(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    saved = session.get(watchlists.Watchlist, _subscriber(request, session).id)
    if saved is None:
        raise HTTPException(status_code=404, detail="No watchlist has been saved yet.")
    return watchlists.describe(saved)


@router.put("/watchlist", summary="Save the models you use and where to send word")
def write_watchlist(
    payload: WatchlistWrite, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Save the ids of the models you call. Once a day the list is reviewed, and a briefing is
    sent when there is news for it: to `webhook_url` (an https address; the body is signed in
    the `X-LLM-Hub-Signature` header with the `webhook_secret` returned when the webhook is
    first set), to the subscription's email address when `email` is true, or both. Without
    either, read `/v1/briefing` yourself."""
    owner = _subscriber(request, session)
    try:
        saved, secret = watchlists.save(
            session, owner, payload.models, payload.webhook_url, payload.email, payload.lang
        )
    except watchlists.WatchlistError as problem:
        raise HTTPException(status_code=422, detail=str(problem)) from problem
    answer = watchlists.describe(saved)
    if secret:
        answer["webhook_secret"] = secret
    if payload.email and not watchlists.mail_configured():
        answer["note"] = (
            "This service has no mail server configured: use a webhook or /v1/briefing."
        )
    return answer


@router.delete("/watchlist", status_code=204, summary="Stop being told")
def delete_watchlist(request: Request, session: Session = Depends(get_session)) -> None:
    watchlists.remove(session, _subscriber(request, session))
