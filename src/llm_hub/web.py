"""Server-rendered pages: pick a model by task, read its profile, compare, integrate."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.catalog import engine, history
from llm_hub.catalog.intel import MAX_COMPARE, IntelService
from llm_hub.catalog.service import CatalogService
from llm_hub.config import PACKAGE_ROOT, get_settings
from llm_hub.database import get_session
from llm_hub.domain.strengths import (
    AGENT_ROLES,
    BASIS_LABELS,
    DIMENSIONS,
    GROUPS,
    PRIORITY_TEXT,
)
from llm_hub.models import ModelVersion

PUBLIC_SITE = "https://yunbaozhou.github.io/llm-hub"

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=PACKAGE_ROOT / "templates")

MODALITY_LABELS = {
    "text": "文本",
    "image": "图片",
    "audio": "音频",
    "video": "视频",
    "file": "文件",
}
FEATURE_LABELS = {
    "tool_calling": "工具调用",
    "structured_output": "结构化输出",
    "streaming": "流式输出",
    "batch": "批处理",
    "prompt_caching": "提示缓存",
    "fine_tuning": "微调",
}
CAPABILITY_LABELS = {"reasoning": "推理", "multilingual": "多语言"}
STATUS_LABELS = {
    "announced": "已公布",
    "preview": "预览",
    "active": "可用",
    "legacy": "旧版",
    "deprecated": "已废弃",
    "retired": "已下线",
    "unknown": "待确认",
}
FRESHNESS_LABELS = {
    "fresh": "近期核验",
    "aging": "半年前核验",
    "stale": "一年前核验",
    "unverified": "未核验",
}
WEIGHT_LABELS = {
    "open": "开放权重",
    "restricted": "受限开放",
    "closed": "仅 API",
    "unknown": "未说明",
}
CHANNEL_TYPE_LABELS = {"native": "官方 API", "cloud": "云平台", "aggregator": "聚合平台"}
CURRENCY_SYMBOLS = {"USD": "$", "CNY": "¥", "EUR": "€"}
# Dimensions offered as one-tap choices on the home page, in reading order.
FINDER_DIMENSIONS = [
    "coding",
    "agentic",
    "reasoning",
    "knowledge_work",
    "writing",
    "vision",
    "computer_use",
    "long_context",
    "speed",
    "high_volume",
    "cost_efficiency",
    "self_hosting",
]
PAGE_SIZE = 30


def tokens(value: int | None) -> str:
    """Token counts the way Chinese readers say them: 1,050,000 -> 105 万."""
    if not value:
        return "未收录"
    if value >= 10_000:
        amount = value / 10_000
        return f"{amount:.1f}".rstrip("0").rstrip(".") + " 万"
    return f"{value:,}"


def money(value: float | None, currency: str = "USD") -> str:
    if value is None:
        return "—"
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return f"{CURRENCY_SYMBOLS.get(currency, currency + ' ')}{text}"


def day(value: date | datetime | str | None) -> str:
    if not value:
        return "未收录"
    if isinstance(value, str):
        return value[:10]
    return value.strftime("%Y-%m-%d")


def parameters(value: int | None) -> str:
    if not value:
        return ""
    return f"{value / 1e9:.0f}B" if value >= 1e9 else f"{value / 1e6:.0f}M"


templates.env.filters.update(tokens=tokens, money=money, day=day, parameters=parameters)
templates.env.globals.update(
    MODALITY_LABELS=MODALITY_LABELS,
    FEATURE_LABELS=FEATURE_LABELS,
    CAPABILITY_LABELS=CAPABILITY_LABELS,
    STATUS_LABELS=STATUS_LABELS,
    FRESHNESS_LABELS=FRESHNESS_LABELS,
    WEIGHT_LABELS=WEIGHT_LABELS,
    CHANNEL_TYPE_LABELS=CHANNEL_TYPE_LABELS,
    BASIS_LABELS={key: value["zh"] for key, value in BASIS_LABELS.items()},
    DIMENSIONS=DIMENSIONS,
    GROUPS=GROUPS,
)


def render(request: Request, name: str, status_code: int = 200, **context: Any) -> HTMLResponse:
    settings = get_settings()
    base = settings.base_path.rstrip("/")
    return templates.TemplateResponse(
        request=request,
        name=name,
        status_code=status_code,
        context={
            "app_name": settings.app_name,
            "base": base,
            "static_site": settings.static_site,
            "public_base_url": settings.public_base_url.rstrip("/"),
            "public_site": PUBLIC_SITE,
            "page": name.removesuffix(".html"),
            "catalog_url": f"{base}/api/catalog.json"
            if settings.static_site
            else f"{base}/v1/catalog",
            "status_code": status_code,
            **context,
        },
    )


def intel(session: Session = Depends(get_session)) -> IntelService:
    return IntelService(session)


def _csv(value: str | None) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()] if value else []


@router.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    strength: list[str] = Query(default_factory=list),
    min_context: int | None = Query(default=None, ge=1),
    open_weights: bool = False,
    session: Session = Depends(get_session),
) -> HTMLResponse:
    service = IntelService(session)
    wanted = [item for value in strength for item in _csv(value) if item in DIMENSIONS]
    result = service.recommend(
        strengths=wanted,
        min_context=min_context,
        open_weights=True if open_weights else None,
        limit=8,
        lang="zh",
    )
    return render(
        request,
        "home.html",
        result=result,
        wanted=wanted,
        min_context=min_context,
        open_weights=open_weights,
        finder=[DIMENSIONS[item] for item in FINDER_DIMENSIONS],
        priorities=PRIORITY_TEXT,
        health=CatalogService(session).health(),
        fresh_count=len(service.search(include_stale=False, limit=500, lang="zh")),
    )


@router.get("/cost", response_class=HTMLResponse)
def cost_page(request: Request, service: IntelService = Depends(intel)) -> HTMLResponse:
    return render(request, "cost.html", index=service.strengths_index("zh"))


@router.get("/team", response_class=HTMLResponse)
def team_page(request: Request) -> HTMLResponse:
    return render(request, "team.html", roles=list(AGENT_ROLES.values()))


@router.get("/route", response_class=HTMLResponse)
def route_page(request: Request) -> HTMLResponse:
    return render(
        request,
        "route.html",
        finder=[DIMENSIONS[item] for item in FINDER_DIMENSIONS],
        priorities=PRIORITY_TEXT,
    )


@router.get("/lifecycle", response_class=HTMLResponse)
def lifecycle_page(request: Request, service: IntelService = Depends(intel)) -> HTMLResponse:
    document = service.catalog()
    rows = engine.lifecycle_calendar(document["models"], document["today"])
    return render(
        request,
        "lifecycle.html",
        upcoming=[row for row in rows if row["days_left"] is not None and row["days_left"] >= 0],
        past=[row for row in rows if row["days_left"] is None or row["days_left"] < 0],
        today=document["today"],
    )


def recorded_changes() -> tuple[list[dict[str, Any]], str]:
    """Events from the file named by ``history_path``, and when that file was written."""
    path = get_settings().history_path
    try:
        text = Path(path).read_text(encoding="utf-8") if path else ""
    except OSError:
        text = ""
    events, generated_at = history.parse_document(text)
    return events, generated_at or datetime.now(UTC).isoformat(timespec="seconds")


@router.get("/changes", response_class=HTMLResponse)
def changes_page(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    events, _ = recorded_changes()
    profiles = select(ModelVersion.slug).where(ModelVersion.is_active.is_(True))
    return render(
        request,
        "changes.html",
        days=history.group_by_date(events),
        total=len(events),
        limit=history.HISTORY_LIMIT,
        labels=history.TYPE_ZH,
        # Only models that still have a profile page are linked.
        known=set(session.scalars(profiles)),
        configured=bool(get_settings().history_path),
    )


@router.get("/feed.xml")
def changes_feed() -> Response:
    events, generated_at = recorded_changes()
    site = get_settings().public_base_url.rstrip("/")
    return Response(history.atom_feed(events, site, generated_at), media_type=history.ATOM_TYPE)


@router.get("/models", response_class=HTMLResponse)
def models(
    request: Request,
    q: str | None = None,
    provider: str | None = None,
    strength: str | None = None,
    archive: bool = False,
    page: int = Query(default=1, ge=1),
    session: Session = Depends(get_session),
) -> HTMLResponse:
    service = IntelService(session)
    static_site = get_settings().static_site
    size = 1000 if static_site else PAGE_SIZE
    archive = archive or static_site
    strength = strength if strength in DIMENSIONS else None
    cards = service.search(
        q=q or None,
        provider=provider or None,
        strength=strength,
        include_stale=archive,
        limit=1000,
        lang="zh",
    )
    start = (page - 1) * size
    providers = CatalogService(session).providers(None, 100, None)["data"]
    return render(
        request,
        "models.html",
        cards=cards[start : start + size],
        total=len(cards),
        page_number=page,
        has_next=start + size < len(cards),
        q=q or "",
        provider=provider or "",
        strength=strength or "",
        archive=archive,
        providers=providers,
        index=service.strengths_index("zh"),
    )


@router.get("/models/{slug}", response_class=HTMLResponse)
def model_profile(request: Request, slug: str, session: Session = Depends(get_session)) -> Response:
    service = IntelService(session)
    profile = service.profile(slug, "zh")
    if not profile:
        raise HTTPException(status_code=404, detail="Model not found")
    if profile["slug"] != slug:
        return RedirectResponse(f"/models/{profile['slug']}", status_code=307)
    detail = CatalogService(session).version_detail(profile["id"]) or {}
    siblings = [
        card
        for card in service.search(provider=profile["provider"]["slug"], limit=6, lang="zh")
        if card["slug"] != slug
    ][:4]
    replacement = (
        service.find(profile["lifecycle"]["replaced_by"])
        if profile["lifecycle"]["replaced_by"]
        else None
    )
    return render(
        request,
        "model.html",
        model=profile,
        replacement={"slug": replacement.slug, "name": replacement.display_name}
        if replacement
        else None,
        evidence=detail.get("evidence", []),
        siblings=siblings,
    )


@router.get("/compare", response_class=HTMLResponse)
def compare(
    request: Request, models: str | None = None, service: IntelService = Depends(intel)
) -> HTMLResponse:
    identifiers = _csv(models)[:MAX_COMPARE]
    comparison = service.compare(identifiers, "zh") if identifiers else None
    options = service.search(include_stale=False, limit=200, lang="zh")
    return render(
        request, "compare.html", comparison=comparison, options=options, selected=identifiers
    )


@router.get("/providers", response_class=HTMLResponse)
def providers(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    rows = CatalogService(session).providers(None, 100, None)["data"]
    fresh: dict[str, int] = {}
    for card in IntelService(session).search(include_stale=False, limit=500, lang="zh"):
        fresh[card["provider"]["slug"]] = fresh.get(card["provider"]["slug"], 0) + 1
    rows.sort(key=lambda item: (-fresh.get(item["slug"], 0), item["name"].lower()))
    return render(request, "providers.html", providers=rows, fresh=fresh)


@router.get("/providers/{slug}", response_class=HTMLResponse)
def provider_detail(
    request: Request, slug: str, session: Session = Depends(get_session)
) -> HTMLResponse:
    detail = CatalogService(session).provider_detail(slug)
    if not detail:
        raise HTTPException(status_code=404, detail="Provider not found")
    cards = IntelService(session).search(provider=slug, limit=500, lang="zh")
    return render(
        request,
        "provider.html",
        provider=detail,
        current=[card for card in cards if not card["archived"]],
        archived=[card for card in cards if card["archived"]],
    )


@router.get("/developers", response_class=HTMLResponse)
def developers(request: Request, service: IntelService = Depends(intel)) -> HTMLResponse:
    return render(request, "developers.html", index=service.strengths_index("zh"))


@router.get("/api")
@router.get("/docs/api")
def legacy_api_page() -> RedirectResponse:
    return RedirectResponse("/developers", status_code=307)


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request) -> HTMLResponse:
    return render(request, "admin.html")


@router.get("/llms.txt", response_class=PlainTextResponse)
def llms_txt(service: IntelService = Depends(intel)) -> str:
    base = get_settings().public_base_url.rstrip("/")
    dimensions = "\n".join(
        f"- `{item['id']}`: {item['description']}"
        for item in service.strengths_index("en")["dimensions"]
    )
    site = PUBLIC_SITE
    roles = ", ".join(AGENT_ROLES)
    return f"""# LLM Hub

> A decision layer for choosing large language models. Ask for one model, price a
> workload, staff a multi-agent team per role, or check whether a model id is still
> valid. Every answer returns the rule that produced it and links to its evidence:
> independent measurements (Epoch AI, CC BY 4.0), provider statements, or rules
> derived from verified specs. There is no proprietary score.

## Data files (no key, CORS-enabled, refreshed daily)

- [Whole catalog]({site}/api/catalog.json): models, strengths with evidence, measurements,
  price tiers, lifecycle, API ids per channel, agent roles and rule texts
- [One model]({site}/api/models/gpt-6.2-sol.json): keyed by API model id
- [Lifecycle calendar]({site}/api/lifecycle.json): deprecated and retired models, replacements
- [Change history]({site}/api/changes.json): models added, removed, deprecated, given a
  retirement date or replacement, repriced or resized; newest first, with before and after
- [Changes as Atom]({site}/feed.xml): the same events as a feed to subscribe to
- [Decision engine]({site}/static/engine.js): dependency-free JavaScript; with the catalog
  file it reproduces every answer offline (`decide`, `route`, `planTeam`, `costTable`,
  `check`)

## MCP

- Local (stdio, ships its own data): `uvx --from git+https://github.com/yunbaozhou/llm-hub llm-hub mcp`
- Remote (Streamable HTTP) when you run the service: {base}/mcp
- Tools: decide_model, route_models, plan_agent_team, estimate_cost, check_model,
  list_lifecycle, recommend_models, get_model, compare_models, search_models,
  list_strengths, list_changes
- route_models is for a fixed set of models (your keys, your gateway): it returns which to
  call first and the order to fall back in, and never picks outside the list.

## REST (when you run the service)

- [Decide]({base}/v1/decisions?task=refactor%20a%20large%20codebase&priority=balanced):
  priority is quality, balanced or budget; add input_tokens, output_tokens, requests
- [Order your own models]({base}/v1/routes?models=claude-sonnet-5-6,gpt-6.2-sol&strength=coding):
  primary, ordered fallbacks, excluded ids with reasons, and a routing block in your spelling
- [Agent team]({base}/v1/teams?roles=planner,coder,reviewer): roles are {roles}; add
  models=... to staff the team only from the models you have
- [Costs]({base}/v1/costs?input_tokens=3000&output_tokens=1000&requests=100000)
- [Check a model id]({base}/v1/check?model=gpt-4.1)
- [Lifecycle]({base}/v1/lifecycle)
- [Model profile]({base}/v1/models/claude-opus-5-6/profile): accepts an API model id or slug
- [Compare models]({base}/v1/comparisons?models=gpt-6.2-sol,claude-sonnet-5-6)
- [Search models]({base}/v1/models?strength=coding)
- [Strength taxonomy]({base}/v1/strengths)
- [Change feed]({base}/v1/changes)
- OpenAPI: {base}/v1/openapi.json

## How answers are decided

1. Keep models that are in service, recently verified, and meet the hard constraints.
2. Prefer models with evidence for more of the requested strengths, then stronger evidence
   (independent measurement > provider statement > derived from specs).
3. quality: break ties with the independent Epoch Capabilities Index.
   balanced: the cheapest of the top third by evidence and index.
   budget: the cheapest that meets every requirement, priced for your workload.
4. Fallbacks always come from other providers. When you give your own list (`route`),
   every usable model gets a place, each fallback step changes provider while one is left,
   and deprecated models go last.

## Strength ids

{dimensions}
"""
