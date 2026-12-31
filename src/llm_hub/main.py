import hashlib
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from llm_hub.api.admin import router as admin_router
from llm_hub.api.intel_routes import router as intel_router
from llm_hub.api.pagination import InvalidCursor
from llm_hub.api.routes import router
from llm_hub.catalog import recorded
from llm_hub.catalog.intel import IntelService
from llm_hub.catalog.provider_metadata import PROVIDER_LOGO_CSP_SOURCES
from llm_hub.config import PACKAGE_ROOT, get_settings
from llm_hub.database import SessionLocal, create_schema
from llm_hub.mcp_server import McpMount, McpPathAlias, build_mcp
from llm_hub.seed import seed_catalog
from llm_hub.web import render
from llm_hub.web import router as web_router
from llm_hub.web_queries import router as web_query_router

settings = get_settings()
mcp_mount = McpMount()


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
    if not settings.static_site:
        # A restart is how new data arrives: note what changed since the last one.
        with SessionLocal() as session:
            recorded.record(session, IntelService(session).catalog())
    server = build_mcp()
    previous, mcp_mount.app = mcp_mount.app, server.streamable_http_app()
    try:
        async with server.session_manager.run():
            yield
    finally:
        mcp_mount.app = previous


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
    StaticFiles(directory=PACKAGE_ROOT / "static"),
    name="static",
)
app.mount("/mcp", mcp_mount, name="mcp")
app.add_middleware(McpPathAlias)
app.include_router(router)
app.include_router(intel_router)
app.include_router(web_query_router)
app.include_router(web_router)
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
        headers["Cache-Control"] = (
            "private, max-age=60"
            if getattr(request.state, "api_key_id", None)
            else "public, max-age=60, stale-while-revalidate=300"
        )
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
    expires = getattr(request.state, "subscription_expires", None)
    if expires:
        response.headers["X-Subscription-Expires"] = expires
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
        402: "subscription_inactive",
        403: "forbidden",
        404: "not_found",
        422: "invalid_request",
        429: "rate_limited",
    }.get(exc.status_code, "request_error")
    path = request.url.path
    if not path.startswith(("/v1/", "/admin/api", "/mcp", "/web/")) and "text/html" in request.headers.get(
        "accept", ""
    ):
        return render(request, "error.html", status_code=exc.status_code)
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
        {"issues": jsonable_encoder(exc.errors())},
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
