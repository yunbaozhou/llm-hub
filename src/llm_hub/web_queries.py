"""The pages' own queries: computed here, so the catalog never goes to the browser whole.

Every interactive page (decide, cost, team, route, lifecycle check, compare) posts its
form to ``/web/query`` and gets back the engine's result plus only the model records
that result shows. These endpoints are free and are not the API: they answer a page
that this service rendered (a signed, short-lived token in the page), from the same
origin, at a per-visitor rate. Programs and agents use ``/v1`` and ``/mcp`` with a
subscription key.
"""

import hashlib
import hmac
import time
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from llm_hub.api.security import rate_limiter
from llm_hub.catalog import engine
from llm_hub.catalog.intel import MAX_COMPARE, IntelService
from llm_hub.config import get_settings
from llm_hub.database import get_session

MAX_LIST = 50
MAX_REVIEW = 100
MAX_TEXT = 240
SHOWN_CANDIDATES = 8
INPUTS = ("text", "image", "audio", "video", "file")


def page_token(now: float | None = None) -> str:
    """Signed timestamp put into every page; a page query has to send it back."""
    stamp = str(int(now if now is not None else time.time()))
    return f"{stamp}.{_sign(stamp)}"


def _sign(stamp: str) -> str:
    secret = get_settings().cursor_secret.encode()
    return hmac.new(secret, f"page:{stamp}".encode(), hashlib.sha256).hexdigest()[:32]


def valid_page_token(token: str | None, now: float | None = None) -> bool:
    stamp, _, signature = (token or "").partition(".")
    if not stamp.isdigit() or not hmac.compare_digest(signature, _sign(stamp)):
        return False
    age = (now if now is not None else time.time()) - int(stamp)
    return -60 <= age <= get_settings().page_token_hours * 3600


def page_guard(
    request: Request,
    response: Response,
    x_page_token: str | None = Header(default=None),
    origin: str | None = Header(default=None),
    sec_fetch_site: str | None = Header(default=None),
) -> None:
    settings = get_settings()
    if not valid_page_token(x_page_token):
        raise HTTPException(status_code=403, detail="This page has expired. Reload it.")
    if sec_fetch_site not in (None, "same-origin"):
        raise HTTPException(status_code=403, detail="Page queries are answered to this site only.")
    if origin:
        allowed = {request.headers.get("host", ""), urlsplit(settings.public_base_url).netloc}
        if urlsplit(origin).netloc not in allowed:
            raise HTTPException(
                status_code=403, detail="Page queries are answered to this site only."
            )
    visitor = request.client.host if request.client else "unknown"
    request.state.rate_limit_remaining = rate_limiter.check(
        f"web:{visitor}", settings.web_rate_limit_per_minute
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"


router = APIRouter(prefix="/web", include_in_schema=False, dependencies=[Depends(page_guard)])


class PageQuery(BaseModel):
    kind: Literal["decide", "cost", "team", "route", "check", "compare", "review"]
    params: dict[str, Any] = Field(default_factory=dict)


@router.get("/meta")
def meta(session: Session = Depends(get_session)) -> dict[str, Any]:
    """The vocabulary a page needs to word an answer: labels, rule texts, roles. No models,
    and no change history (a review returns the changes that concern its own models)."""
    document = IntelService(session).catalog()
    document.pop("models")
    document.pop("changes")
    return document


@router.post("/query")
def query(payload: PageQuery, session: Session = Depends(get_session)) -> dict[str, Any]:
    document = IntelService(session).catalog()
    return HANDLERS[payload.kind](document, payload.params)


def _texts(value: Any, limit: int = MAX_LIST) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item)[:MAX_TEXT] for item in value[:limit] if isinstance(item, str | int | float)]


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return float(value)


def _priority(value: Any, default: str | None = "balanced") -> str | None:
    return value if value in engine.PRIORITIES else default


def _wanted(document: dict[str, Any], value: Any) -> list[str]:
    known = [item["id"] for item in document["dimensions"]]
    asked = set(_texts(value))
    return [item for item in known if item in asked]


def _workload(value: Any) -> dict[str, float] | None:
    if not isinstance(value, dict):
        return None
    return {
        "input_tokens": _number(value.get("input_tokens")) or 0,
        "output_tokens": _number(value.get("output_tokens")) or 0,
        "requests": _number(value.get("requests")) or 1,
        "cached_fraction": min(_number(value.get("cached_fraction")) or 0, 1),
    }


def _constraints(value: Any) -> dict[str, Any]:
    value = value if isinstance(value, dict) else {}
    min_context = _number(value.get("min_context"))
    return {
        "min_context": int(min_context) if min_context else None,
        "open_weights": True if value.get("open_weights") is True else None,
        "inputs": [item for item in _texts(value.get("inputs")) if item in INPUTS],
        "max_monthly_usd": _number(value.get("max_monthly_usd")),
    }


def _brief(value: Any) -> Any:
    """Replace every whole model record inside a result with its name card."""
    if isinstance(value, dict):
        if "strengths" in value and "call" in value:
            return engine.brief(value)
        return {key: _brief(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_brief(item) for item in value]
    return value


def _trim(decision: dict[str, Any] | None, keep: int = 0) -> dict[str, Any] | None:
    """A decision without its full candidate list, which only the decision page shows."""
    if decision is None:
        return None
    return {**decision, "ranking": decision.get("ranking", [])[:keep]}


def _records(document: dict[str, Any], slugs: list[str]) -> dict[str, Any]:
    by_slug = {model["slug"]: model for model in document["models"]}
    board = sorted(
        (
            model
            for model in document["models"]
            if not model["archived"] and model["index"] is not None
        ),
        key=lambda model: -model["index"],
    )
    places = {model["slug"]: place for place, model in enumerate(board, start=1)}
    return {
        slug: {**by_slug[slug], "index_place": places.get(slug, 0), "index_total": len(board)}
        for slug in dict.fromkeys(slugs)
        if slug in by_slug
    }


def decide(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    decision = engine.decide(
        document["models"],
        _wanted(document, params.get("wanted")),
        document["today"],
        _priority(params.get("priority")),
        _constraints(params.get("constraints")),
        _workload(params.get("workload")),
    )
    result = _trim(decision, SHOWN_CANDIDATES)
    assert result is not None
    return {
        "result": _brief(result),
        "models": _records(document, [entry["slug"] for entry in result["ranking"]]),
    }


def cost(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    rows = engine.cost_table(
        document["models"],
        _workload(params.get("workload")) or {},
        document["today"],
        _wanted(document, params.get("wanted")),
    )
    return {
        "result": [
            {
                # The table shows a name, an id and which price tier applied: nothing else.
                "model": {**engine.brief(row["model"]), "price": row["model"]["price"]},
                "cost": row["cost"],
            }
            for row in rows
        ]
    }


def team(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    chosen = set(_texts(params.get("roles")))
    roles = [role for role in document["roles"] if role["id"] in chosen]
    pool = _texts(params.get("pool"))
    only = engine.resolve_slugs(document["models"], pool) if pool else None
    constraints = {
        "open_weights": True if params.get("open_weights") is True else None,
        "only": only,
    }
    plan = engine.plan_team(
        document["models"],
        roles,
        document["today"],
        constraints,
        None,
        _priority(params.get("priority"), None),
    )
    return {
        "result": {
            "plan": _brief([{**item, "decision": _trim(item["decision"])} for item in plan]),
            "missing": [item for item in pool if not engine.resolve(document["models"], item)],
            "only_count": len(only) if only is not None else None,
        }
    }


def route(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    limits = _constraints(params.get("constraints"))
    ids = _texts(params.get("ids"))
    # One label for every model: the page asks only whether they share an endpoint.
    shared = str(params.get("shared_endpoint") or "")[:60]
    result = engine.route(
        document["models"],
        ids,
        _wanted(document, params.get("wanted")),
        document["today"],
        _priority(params.get("priority")),
        {"min_context": limits["min_context"], "inputs": limits["inputs"]},
        None,
        params.get("diversify") is not False,
        {name: shared for name in ids} if shared else None,
    )
    return {"result": _brief(result)}


def review(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    since = str(params.get("since") or "")[:10] or None
    result = engine.review(
        document["models"],
        _texts(params.get("ids"), MAX_REVIEW),
        document["today"],
        document["changes"],
        since,
    )
    return {"result": result}


def check(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    result = engine.check(
        document["models"], str(params.get("query", ""))[:MAX_TEXT], document["today"]
    )
    if result.get("alternatives"):
        result["alternatives"] = _trim(result["alternatives"])
    return {"result": _brief(result)}


def compare(document: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    found = [
        engine.resolve(document["models"], slug)
        for slug in _texts(params.get("slugs"), MAX_COMPARE)
    ]
    return {
        "result": {
            "slugs": [model["slug"] for model in found if model],
            # Every model that can be added to the comparison, by name only.
            "options": [
                {
                    "slug": model["slug"],
                    "name": model["name"],
                    "provider_name": model["provider_name"],
                }
                for model in document["models"]
                if not model["archived"]
            ],
        },
        "models": _records(document, [model["slug"] for model in found if model]),
    }


HANDLERS = {
    "decide": decide,
    "cost": cost,
    "team": team,
    "route": route,
    "check": check,
    "compare": compare,
    "review": review,
}
