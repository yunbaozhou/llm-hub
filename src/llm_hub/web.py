"""Server-rendered pages: pick a model by task, read its profile, compare, integrate.

Every page is served in Chinese at its own path and in English under ``/en``; the
interface text comes from ``llm_hub.i18n`` and the catalog data from the same read model.
"""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.routing import APIRoute
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from jinja2.runtime import Context
from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.catalog import engine, exporters, history, recorded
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
from llm_hub.i18n import provider_description, translator
from llm_hub.models import ModelVersion
from llm_hub.web_queries import page_token

PUBLIC_SITE = "https://yunbaozhou.github.io/llm-hub"

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=PACKAGE_ROOT / "templates")

# Labels for catalog values, in both interface languages.
MODALITY_LABELS = {
    "text": {"zh": "文本", "en": "Text"},
    "image": {"zh": "图片", "en": "Image"},
    "audio": {"zh": "音频", "en": "Audio"},
    "video": {"zh": "视频", "en": "Video"},
    "file": {"zh": "文件", "en": "File"},
}
FEATURE_LABELS = {
    "tool_calling": {"zh": "工具调用", "en": "Tool calling"},
    "structured_output": {"zh": "结构化输出", "en": "Structured output"},
    "streaming": {"zh": "流式输出", "en": "Streaming"},
    "batch": {"zh": "批处理", "en": "Batch"},
    "prompt_caching": {"zh": "提示缓存", "en": "Prompt caching"},
    "fine_tuning": {"zh": "微调", "en": "Fine-tuning"},
}
CAPABILITY_LABELS = {
    "reasoning": {"zh": "推理", "en": "Reasoning"},
    "multilingual": {"zh": "多语言", "en": "Multilingual"},
}
STATUS_LABELS = {
    "announced": {"zh": "已公布", "en": "Announced"},
    "preview": {"zh": "预览", "en": "Preview"},
    "active": {"zh": "可用", "en": "Available"},
    "legacy": {"zh": "旧版", "en": "Legacy"},
    "deprecated": {"zh": "已废弃", "en": "Deprecated"},
    "retired": {"zh": "已下线", "en": "Retired"},
    "unknown": {"zh": "待确认", "en": "Unconfirmed"},
}
FRESHNESS_LABELS = {
    "fresh": {"zh": "近期核验", "en": "Verified recently"},
    "aging": {"zh": "半年前核验", "en": "Verified over six months ago"},
    "stale": {"zh": "一年前核验", "en": "Verified over a year ago"},
    "unverified": {"zh": "未核验", "en": "Not verified"},
}
WEIGHT_LABELS = {
    "open": {"zh": "开放权重", "en": "Open weights"},
    "restricted": {"zh": "受限开放", "en": "Restricted access"},
    "closed": {"zh": "仅 API", "en": "API only"},
    "unknown": {"zh": "未说明", "en": "Not stated"},
}
CHANNEL_TYPE_LABELS = {
    "native": {"zh": "官方 API", "en": "Provider API"},
    "cloud": {"zh": "云平台", "en": "Cloud platform"},
    "aggregator": {"zh": "聚合平台", "en": "Aggregator"},
}
ID_TYPE_LABELS = {
    "fixed": {"zh": "固定版本", "en": "Fixed version"},
    "alias": {"zh": "动态别名", "en": "Moving alias"},
    "channel": {"zh": "渠道专用", "en": "Channel-specific"},
}
# The interface names the three kinds of evidence in its own words; the API keeps its labels.
EVIDENCE_LABELS = {
    "benchmark": {"zh": BASIS_LABELS["benchmark"]["zh"], "en": "Measured"},
    "provider_declared": {
        "zh": BASIS_LABELS["provider_declared"]["zh"],
        "en": "Provider statement",
    },
    "rule_derived": {"zh": BASIS_LABELS["rule_derived"]["zh"], "en": "Derived from specs"},
}
LABELS = {
    "MODALITY_LABELS": MODALITY_LABELS,
    "FEATURE_LABELS": FEATURE_LABELS,
    "CAPABILITY_LABELS": CAPABILITY_LABELS,
    "STATUS_LABELS": STATUS_LABELS,
    "FRESHNESS_LABELS": FRESHNESS_LABELS,
    "WEIGHT_LABELS": WEIGHT_LABELS,
    "CHANNEL_TYPE_LABELS": CHANNEL_TYPE_LABELS,
    "ID_TYPE_LABELS": ID_TYPE_LABELS,
    "BASIS_LABELS": EVIDENCE_LABELS,
}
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


def token_count(value: int | None, lang: str = "zh") -> str:
    """Token counts the way each language says them: 1,050,000 -> 105 万, or 1.05M."""
    if not value:
        return translator(lang)("未收录")
    if lang == "en":
        # Half-up on whole numbers, so desk.js prints the same digits in the browser.
        if value >= 999_950:
            hundredths = (value + 5_000) // 10_000
            return f"{hundredths // 100}.{hundredths % 100:02d}".rstrip("0").rstrip(".") + "M"
        if value >= 10_000:
            tenths = (value + 50) // 100
            return f"{tenths // 10}.{tenths % 10}".removesuffix(".0") + "K"
        return f"{value:,}"
    if value >= 10_000:
        amount = value / 10_000
        return f"{amount:.1f}".rstrip("0").rstrip(".") + " 万"
    return f"{value:,}"


@pass_context
def tokens(context: Context, value: int | None) -> str:
    return token_count(value, context.get("lang", "zh"))


def money(value: float | None, currency: str = "USD") -> str:
    if value is None:
        return "—"
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return f"{CURRENCY_SYMBOLS.get(currency, currency + ' ')}{text}"


@pass_context
def day(context: Context, value: date | datetime | str | None) -> str:
    if not value:
        return translator(context.get("lang", "zh"))("未收录")
    if isinstance(value, str):
        return value[:10]
    return value.strftime("%Y-%m-%d")


def parameters(value: int | None) -> str:
    if not value:
        return ""
    return f"{value / 1e9:.0f}B" if value >= 1e9 else f"{value / 1e6:.0f}M"


templates.env.filters.update(tokens=tokens, money=money, day=day, parameters=parameters)
# Gateways and SDKs a route can be exported for, by the short name shown in the form.
EXPORT_TARGETS = {key: target["title"].split(" (")[0] for key, target in exporters.TARGETS.items()}
templates.env.globals.update(DIMENSIONS=DIMENSIONS, GROUPS=GROUPS, EXPORT_TARGETS=EXPORT_TARGETS)


def language(request: Request) -> str:
    """The language of a page is in its path: English lives under /en, Chinese at the root."""
    path = request.url.path
    return "en" if path == "/en" or path.startswith("/en/") else "zh"


def labels(lang: str) -> dict[str, dict[str, str]]:
    return {
        name: {key: text[lang] for key, text in table.items()} for name, table in LABELS.items()
    }


def render(request: Request, name: str, status_code: int = 200, **context: Any) -> HTMLResponse:
    settings = get_settings()
    base = settings.base_path.rstrip("/")
    lang = language(request)
    # The same page in each language: /cost and /en/cost. Static pages are directories.
    path = (request.url.path[3:] if lang == "en" else request.url.path) or "/"
    if settings.static_site and not path.endswith("/"):
        path += "/"
    pair = {"zh": path, "en": f"/en{path}"}
    other = "zh" if lang == "en" else "en"
    query = f"?{request.url.query}" if request.url.query and not settings.static_site else ""
    site = PUBLIC_SITE if settings.static_site else settings.public_base_url.rstrip("/")
    return templates.TemplateResponse(
        request=request,
        name=name,
        status_code=status_code,
        context={
            "app_name": settings.app_name,
            "base": base,
            "lang": lang,
            "t": translator(lang),
            # Page links carry the language; static assets and data files do not.
            "prefix": f"{base}/en" if lang == "en" else base,
            "switch_url": f"{base}{pair[other]}{query}",
            "alternates": [
                ("zh-Hans", site + pair["zh"]),
                ("en", site + pair["en"]),
                ("x-default", site + pair["zh"]),
            ]
            if status_code == 200
            else [],
            **labels(lang),
            "static_site": settings.static_site,
            "public_base_url": settings.public_base_url.rstrip("/"),
            "public_site": PUBLIC_SITE,
            "page": name.removesuffix(".html"),
            # The static site computes in the browser from one data file. The service
            # computes here: a page gets a signed token for its queries instead of the data.
            "catalog_url": f"{base}/api/catalog.json" if settings.static_site else "",
            "page_token": "" if settings.static_site else page_token(),
            # /v1 and /mcp need a subscription key (see /pricing).
            "subscription": settings.api_key_required and not settings.static_site,
            "subscription_price": settings.subscription_price,
            "subscription_contact": settings.subscription_contact,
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
    lang: str = Depends(language),
) -> HTMLResponse:
    service = IntelService(session)
    wanted = [item for value in strength for item in _csv(value) if item in DIMENSIONS]
    result = service.recommend(
        strengths=wanted,
        min_context=min_context,
        open_weights=True if open_weights else None,
        limit=8,
        lang=lang,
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
        fresh_count=len(service.search(include_stale=False, limit=500, lang=lang)),
    )


@router.get("/cost", response_class=HTMLResponse)
def cost_page(
    request: Request, service: IntelService = Depends(intel), lang: str = Depends(language)
) -> HTMLResponse:
    return render(request, "cost.html", index=service.strengths_index(lang))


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


@router.get("/watch", response_class=HTMLResponse)
def watch_page(request: Request) -> HTMLResponse:
    return render(request, "watch.html")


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


def recorded_changes(session: Session | None = None) -> tuple[list[dict[str, Any]], str]:
    """The change history and when it was written: on the service what it recorded itself,
    on the static site the events in the file named by ``history_path``."""
    if session is not None and not get_settings().static_site:
        events = recorded.events(session)
        if events:
            return events, datetime.now(UTC).isoformat(timespec="seconds")
    path = get_settings().history_path
    try:
        text = Path(path).read_text(encoding="utf-8") if path else ""
    except OSError:
        text = ""
    events, generated_at = history.parse_document(text)
    return events, generated_at or datetime.now(UTC).isoformat(timespec="seconds")


@router.get("/changes", response_class=HTMLResponse)
def changes_page(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    events, _ = recorded_changes(session)
    profiles = select(ModelVersion.slug).where(ModelVersion.is_active.is_(True))
    return render(
        request,
        "changes.html",
        days=history.group_by_date(events),
        total=len(events),
        limit=history.HISTORY_LIMIT,
        labels=history.TYPE_EN if language(request) == "en" else history.TYPE_ZH,
        # Only models that still have a profile page are linked.
        known=set(session.scalars(profiles)),
        configured=bool(get_settings().history_path),
    )


@router.get("/feed.xml")
def changes_feed(session: Session = Depends(get_session)) -> Response:
    events, generated_at = recorded_changes(session)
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
    lang: str = Depends(language),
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
        lang=lang,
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
        index=service.strengths_index(lang),
    )


@router.get("/models/{slug}", response_class=HTMLResponse)
def model_profile(
    request: Request,
    slug: str,
    session: Session = Depends(get_session),
    lang: str = Depends(language),
) -> Response:
    service = IntelService(session)
    profile = service.profile(slug, lang)
    if not profile:
        raise HTTPException(status_code=404, detail="Model not found")
    if profile["slug"] != slug:
        home = "/en" if lang == "en" else ""
        return RedirectResponse(f"{home}/models/{profile['slug']}", status_code=307)
    detail = CatalogService(session).version_detail(profile["id"]) or {}
    siblings = [
        card
        for card in service.search(provider=profile["provider"]["slug"], limit=6, lang=lang)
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
    request: Request,
    models: str | None = None,
    service: IntelService = Depends(intel),
    lang: str = Depends(language),
) -> HTMLResponse:
    identifiers = _csv(models)[:MAX_COMPARE]
    comparison = service.compare(identifiers, lang) if identifiers else None
    options = service.search(include_stale=False, limit=200, lang=lang)
    return render(
        request, "compare.html", comparison=comparison, options=options, selected=identifiers
    )


@router.get("/providers", response_class=HTMLResponse)
def providers(
    request: Request, session: Session = Depends(get_session), lang: str = Depends(language)
) -> HTMLResponse:
    rows = [
        {**row, "description": provider_description(row["description"], row["name"], lang)}
        for row in CatalogService(session).providers(None, 100, None)["data"]
    ]
    fresh: dict[str, int] = {}
    for card in IntelService(session).search(include_stale=False, limit=500, lang=lang):
        fresh[card["provider"]["slug"]] = fresh.get(card["provider"]["slug"], 0) + 1
    rows.sort(key=lambda item: (-fresh.get(item["slug"], 0), item["name"].lower()))
    return render(request, "providers.html", providers=rows, fresh=fresh)


@router.get("/providers/{slug}", response_class=HTMLResponse)
def provider_detail(
    request: Request,
    slug: str,
    session: Session = Depends(get_session),
    lang: str = Depends(language),
) -> HTMLResponse:
    detail = CatalogService(session).provider_detail(slug)
    if not detail:
        raise HTTPException(status_code=404, detail="Provider not found")
    detail["description"] = provider_description(detail["description"], detail["name"], lang)
    cards = IntelService(session).search(provider=slug, limit=500, lang=lang)
    return render(
        request,
        "provider.html",
        provider=detail,
        current=[card for card in cards if not card["archived"]],
        archived=[card for card in cards if card["archived"]],
    )


@router.get("/developers", response_class=HTMLResponse)
def developers(
    request: Request, service: IntelService = Depends(intel), lang: str = Depends(language)
) -> HTMLResponse:
    return render(request, "developers.html", index=service.strengths_index(lang))


@router.get("/pricing", response_class=HTMLResponse)
def pricing(request: Request) -> HTMLResponse:
    settings = get_settings()
    contact = settings.subscription_contact.strip()
    # An address becomes a mail link; anything else must already be a web link.
    if "@" in contact and "/" not in contact:
        contact_url = f"mailto:{contact}"
    else:
        contact_url = contact if contact.startswith(("https://", "http://")) else ""
    return render(
        request,
        "pricing.html",
        contact_url=contact_url,
        contact_label=contact,
        rate_limit=settings.rate_limit_per_minute,
    )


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
    settings = get_settings()
    if not settings.static_site:
        return _service_index(base, dimensions, roles, settings.api_key_required)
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
- Answers worked out ahead of time, for agents that can fetch a URL but run no code:
  - [Check a model id]({site}/api/check/gpt-4.1.json): verdict, retirement date, replacement,
    what to use instead and what the move changes; one file per API model id
  - [One model for a strength]({site}/api/decide/coding.json): the pick under quality, balanced
    and budget with reasons, evidence and fallbacks; [index]({site}/api/decide/index.json)
  - [Agent team]({site}/api/team.json): a model per role with a routing table
- [Change history]({site}/api/changes.json): models added, removed, deprecated, given a
  retirement date or replacement, repriced or resized; newest first, with before and after
- [Changes as Atom]({site}/feed.xml): the same events as a feed to subscribe to
- [Decision engine]({site}/static/engine.js): dependency-free JavaScript; with the catalog
  file it reproduces every answer offline (`decide`, `route`, `planTeam`, `costTable`,
  `check`)
- [Brief wording]({site}/static/briefs.js) and [gateway exporters]({site}/static/exporters.js):
  the same files the pages use to word migration briefs and price steps, and to write a
  route as LiteLLM, OpenRouter, Vercel AI SDK, Portkey, LangChain or Pydantic AI configuration
- The pages are also in English under {site}/en/

## Command line (Node 20 or later, nothing to deploy)

- `npx -y github:yunbaozhou/llm-hub check <model-id>`: status, retirement date, replacement,
  and what moving to it changes (price, monthly cost, limits, inputs and features)
- `npx -y github:yunbaozhou/llm-hub decide --task "<job>" --budget <usd per month>`
- `npx -y github:yunbaozhou/llm-hub route <id> <id> ... --strength coding --export litellm`
- `npx -y github:yunbaozhou/llm-hub brief <id> <id> ... --since <date>`: for the models you
  use and nothing else, what needs action and what changed (price, status, retirement)
- `npx -y github:yunbaozhou/llm-hub changes`: recent recorded changes to the catalog
- `npx -y github:yunbaozhou/llm-hub doctor --base-url <url> --key-env <NAME> <id> ...`: test
  the models you can call from your machine with your own key (availability, time to first
  token, tool calls). Prints the requests and estimated cost first; sends only with `--run`.
  `--out health.json` then `route --health health.json` orders them by what was measured.
- `npx -y github:yunbaozhou/llm-hub savings usage.csv`: from a usage export, what the same
  work would cost on a model that is no weaker on record
- `route` takes `--same-endpoint` or `--endpoint label=id,id`: models behind one gateway are
  not a fallback for that gateway
- `npx -y github:yunbaozhou/llm-hub scan .`: deprecated and retired model ids in a codebase;
  also a GitHub Action (`uses: yunbaozhou/llm-hub@main`)
- Every command takes `--json` and `--lang en|zh`.
- Agent skill: https://github.com/yunbaozhou/llm-hub/blob/main/skills/llm-hub/SKILL.md

## MCP

- No install (stdio, reads the published catalog): `npx -y github:yunbaozhou/llm-hub mcp`
- Local (stdio, ships its own data): `uvx --from git+https://github.com/yunbaozhou/llm-hub llm-hub mcp`
- Remote (Streamable HTTP) when you run the service: {base}/mcp
- Tools: decide_model, route_models, plan_agent_team, estimate_cost, check_model,
  list_lifecycle, recommend_models, get_model, compare_models, search_models,
  list_strengths, list_changes, review_models (the npx server has all but
  recommend_models and compare_models, and adds estimate_savings)
- review_models: pass every model id you rely on; returns what needs action and what changed
  for them since a date. Run it periodically.
- route_models is for a fixed set of models (your keys, your gateway): it returns which to
  call first and the order to fall back in, and never picks outside the list. Pass `export`
  to get the order as gateway configuration.
- decide_model and route_models take `max_monthly_usd`; check_model returns `migration`;
  estimate_cost returns `warnings` when a workload sits on a price step.

## REST (when you run the service)

- [Decide]({base}/v1/decisions?task=refactor%20a%20large%20codebase&priority=balanced):
  priority is quality, balanced or budget; add input_tokens, output_tokens, requests
- [Order your own models]({base}/v1/routes?models=claude-sonnet-5-6,gpt-6.2-sol&strength=coding):
  primary, ordered fallbacks, excluded ids with reasons, and a routing block in your spelling;
  add export=litellm (or openrouter, vercel, portkey, langchain, pydantic-ai) for configuration
- [Agent team]({base}/v1/teams?roles=planner,coder,reviewer): roles are {roles}; add
  models=... to staff the team only from the models you have
- [Costs]({base}/v1/costs?input_tokens=3000&output_tokens=1000&requests=100000)
- [Check a model id]({base}/v1/check?model=gpt-4.1): verdict, dates, replacement and a
  `migration` brief of what the move changes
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


def _service_index(base: str, dimensions: str, roles: str, keyed: bool) -> str:
    """llms.txt for the running service: pages are free, programs use /v1 and /mcp."""
    access = (
        f"""## Access

- The pages are free to read and use in a browser: {base}/ (English under {base}/en/).
- Programs and agents use the REST API and the MCP endpoint with a subscription key,
  sent as the `X-API-Key` header. One plan, billed by the year: {base}/pricing
- `401`: no key or an unknown key. `402`: the subscription ended; renewing keeps the key.
- [Your own access]({base}/v1/subscription): plan, end date, days left, requests used.
- Do not scrape the pages or call their internal endpoints; the API returns the same
  answers as JSON."""
        if keyed
        else f"""## Access

- This deployment does not ask for a key: the REST API and the MCP endpoint are open.
- The pages are at {base}/ (English under {base}/en/)."""
    )
    key = ' -H "X-API-Key: $LLM_HUB_API_KEY"' if keyed else ""
    return f"""# LLM Hub

> A decision layer for choosing large language models. Ask for one model, price a
> workload, staff a multi-agent team per role, or check whether a model id is still
> valid. Every answer returns the rule that produced it and links to its evidence:
> independent measurements (Epoch AI and Arena, CC BY 4.0), provider statements, or
> rules derived from verified specs. There is no proprietary score.

{access}

## REST

    curl{key} "{base}/v1/check?model=gpt-4.1"

- `GET {base}/v1/decisions?task=...&priority=balanced`: one model for a task; priority is
  quality, balanced or budget; add input_tokens, output_tokens, requests, max_monthly_usd
- `GET {base}/v1/routes?models=id,id,...&strength=coding`: order your own models into a
  primary and fallbacks; add export=litellm (or openrouter, vercel, portkey, langchain,
  pydantic-ai) for gateway configuration
- `GET {base}/v1/teams?roles=planner,coder,reviewer`: a model per agent role; roles are
  {roles}; add models=... to staff the team only from the models you have
- `GET {base}/v1/costs?input_tokens=3000&output_tokens=1000&requests=100000`
- `GET {base}/v1/check?model=<id>`: verdict, retirement date, replacement and a
  `migration` brief of what the move changes
- `GET {base}/v1/lifecycle`: deprecated and retired models
- `GET {base}/v1/models/<id>/profile`, `GET {base}/v1/comparisons?models=a,b`,
  `GET {base}/v1/models?strength=coding`, `GET {base}/v1/strengths`, `GET {base}/v1/changes`
- `GET {base}/v1/briefing?models=id,id,...&since=YYYY-MM-DD`: for the models you use and
  nothing else, what needs action and what changed (price, status, retirement, replacement,
  a later or cheaper model that is no weaker)
- `PUT {base}/v1/watchlist` with `{{"models": [...], "webhook_url": "https://..."}}`: save
  that list; a briefing is sent to the webhook (signed) or by email when there is news
- `GET {base}/v1/routes` also takes `endpoint=label=id,id` and `unreachable=id,id`
- `GET {base}/v1/catalog`: the whole catalog as one document
- OpenAPI: {base}/v1/openapi.json

## MCP

- Streamable HTTP: {base}/mcp{" (send the same `X-API-Key` header)" if keyed else ""}
- Tools: decide_model, route_models, plan_agent_team, estimate_cost, check_model,
  review_models, list_lifecycle, recommend_models, get_model, compare_models,
  search_models, list_strengths, list_changes

## Command line (Node 20 or later)

    export LLM_HUB_API_URL={base}{chr(10) + "    export LLM_HUB_API_KEY=..." if keyed else ""}
    npx -y github:yunbaozhou/llm-hub check <model-id>
    npx -y github:yunbaozhou/llm-hub decide --task "<job>" --budget <usd per month>
    npx -y github:yunbaozhou/llm-hub route <id> <id> ... --strength coding --export litellm
    npx -y github:yunbaozhou/llm-hub brief <id> <id> ... --since <YYYY-MM-DD>
    npx -y github:yunbaozhou/llm-hub doctor --base-url <url> --key-env <NAME> <id> ...
    npx -y github:yunbaozhou/llm-hub savings usage.csv
    npx -y github:yunbaozhou/llm-hub mcp

`doctor` and `savings` run on your machine: the key and the usage file stay there.

## How answers are decided

1. Keep models that are in service, recently verified, and meet the hard constraints.
2. Prefer models with evidence for more of the requested strengths, then stronger evidence
   (independent measurement > provider statement > derived from specs).
3. quality: break ties with the independent Epoch Capabilities Index.
   balanced: the cheapest of the top third by evidence and index.
   budget: the cheapest that meets every requirement, priced for your workload.
4. Fallbacks always come from other providers.

## Strength ids

{dimensions}
"""


# English: every public page again under /en, served by the same handler, which reads the
# language from the path (see ``language``). Keep this at the end of the module, so that a
# page route added anywhere above gets its /en twin; machine endpoints are listed here.
NOT_PAGES = {"/api", "/docs/api", "/admin", "/llms.txt", "/feed.xml"}
for _route in [route for route in router.routes if isinstance(route, APIRoute)]:
    if _route.path not in NOT_PAGES:
        router.add_api_route(
            "/en/" if _route.path == "/" else f"/en{_route.path}",
            _route.endpoint,
            response_class=HTMLResponse,
        )
