import hashlib
import json
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from llm_hub.api.admin import router as admin_router
from llm_hub.api.pagination import InvalidCursor
from llm_hub.api.routes import router
from llm_hub.catalog.provider_metadata import PROVIDER_LOGO_CSP_SOURCES
from llm_hub.config import PROJECT_ROOT, get_settings
from llm_hub.database import SessionLocal, create_schema
from llm_hub.seed import seed_catalog

settings = get_settings()
templates = Jinja2Templates(directory=PROJECT_ROOT / "src" / "llm_hub" / "templates")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.is_production and settings.cursor_secret in {
        "local-development-cursor-secret",
        "replace-in-production",
    }:
        raise RuntimeError("LLM_HUB_CURSOR_SECRET must be replaced in production.")
    create_schema()
    if settings.seed_on_startup:
        with SessionLocal() as session:
            seed_catalog(session)
    yield


app = FastAPI(
    title="LLM Hub API",
    summary="Traceable model release metadata from official sources.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url="/v1/openapi.json",
)
app.mount(
    "/static",
    StaticFiles(directory=PROJECT_ROOT / "src" / "llm_hub" / "static"),
    name="static",
)
app.include_router(router)
app.include_router(admin_router)


@app.middleware("http")
async def response_contract(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"req_{uuid4().hex[:18]}"
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/v1/") and response.status_code == 200:
        body = b"".join([chunk async for chunk in response.body_iterator])
        etag = f'"{hashlib.sha256(body).hexdigest()[:24]}"'
        headers = dict(response.headers)
        headers["ETag"] = etag
        headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
        if request.headers.get("if-none-match") == etag:
            headers.pop("content-length", None)
            headers.pop("content-type", None)
            response = Response(status_code=304, headers=headers)
        else:
            response = Response(
                content=body,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
            )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - started) * 1000:.1f}"
    remaining = getattr(request.state, "rate_limit_remaining", None)
    if remaining is not None:
        response.headers["X-RateLimit-Remaining"] = str(remaining)
    logo_sources = " ".join(PROVIDER_LOGO_CSP_SOURCES)
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; img-src 'self' data: {logo_sources}; "
        "style-src 'self'; "
        "script-src 'self'; connect-src 'self'; base-uri 'self'; frame-ancestors 'none'"
    )
    return response


@app.exception_handler(InvalidCursor)
async def invalid_cursor_handler(request: Request, exc: InvalidCursor) -> JSONResponse:
    return error_response(request, 422, "invalid_cursor", str(exc), {"field": "cursor"})


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = {
        401: "unauthorized",
        404: "not_found",
        422: "invalid_request",
        429: "rate_limited",
    }.get(exc.status_code, "request_error")
    return error_response(request, exc.status_code, code, str(exc.detail), {})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return error_response(
        request,
        422,
        "validation_error",
        "Request validation failed.",
        {"issues": json.loads(exc.json())},
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def catalog_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"app_name": settings.app_name},
    )


@app.get("/providers", response_class=HTMLResponse, include_in_schema=False)
def providers_index_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="providers.html",
        context={"app_name": settings.app_name},
    )


@app.get("/api", response_class=HTMLResponse, include_in_schema=False)
@app.get("/docs/api", response_class=HTMLResponse, include_in_schema=False)
def api_documentation_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="api.html",
        context={"app_name": settings.app_name},
    )


@app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
def admin_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={"app_name": settings.app_name},
    )


@app.get("/providers/{provider_slug}", response_class=HTMLResponse, include_in_schema=False)
def provider_page(request: Request, provider_slug: str) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="provider.html",
        context={"app_name": settings.app_name, "provider_slug": provider_slug},
    )


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": getattr(request.state, "request_id", "unknown"),
            }
        },
    )

