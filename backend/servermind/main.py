"""FastAPI application factory, middleware, and lifespan."""

from __future__ import annotations

import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.staticfiles import StaticFiles

from servermind import __version__
from servermind.app_state import AppState
from servermind.core import telemetry
from servermind.core.config import DEFAULT_DEV_ORIGIN, RuntimeConfig
from servermind.core.errors import AppError
from servermind.core.security import is_loopback_host, origin_is_allowed

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}

LOW_SIGNAL_PATHS = {
    "/api/v1/health",
    "/api/v1/auth/session",
    "/api/v1/analytics/summary",
    "/api/v1/approvals",
    "/api/v1/access-requests",
    "/api/v1/connections",
}


def _hostname(host_header: str | None) -> str:
    if not host_header:
        return ""
    if host_header.startswith("["):
        return host_header.split("]")[0] + "]"
    return host_header.split(":")[0]


class HostValidationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        host = _hostname(request.headers.get("host"))
        if host and host not in ALLOWED_HOSTS and not is_loopback_host(host):
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "INVALID_HOST",
                        "message": "ServerMind only accepts loopback host headers",
                        "details": {"host": host},
                    }
                },
            )
        return await call_next(request)


class OriginGuardMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        state: AppState = request.app.state.servermind
        extra = {DEFAULT_DEV_ORIGIN, state.config.dev_origin}
        origin = request.headers.get("origin")
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and origin
            and not origin_is_allowed(origin, extra=extra)
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "ORIGIN_REJECTED",
                        "message": "Request origin is not allowed",
                        "details": {"origin": origin},
                    }
                },
            )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
        )
        path = request.url.path
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if path == "/" or path.endswith(".html") or path.endswith("/"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; "
                "font-src 'self' data:; "
                "connect-src 'self' http://127.0.0.1:* http://localhost:* ws://127.0.0.1:* ws://localhost:*; "
                "frame-ancestors 'none';",
            )
        return response


class ApiVersionMiddleware(BaseHTTPMiddleware):
    """Advertise the stable API version and deprecation metadata."""

    async def dispatch(self, request: Request, call_next):
        from servermind.core.versioning import API_STATUS, API_VERSION, deprecation_for
        from servermind.mcp.catalog import CATALOG_VERSION

        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("X-ServerMind-API-Version", API_VERSION)
            response.headers.setdefault("X-ServerMind-API-Status", API_STATUS)
            response.headers.setdefault("X-ServerMind-Catalog-Version", CATALOG_VERSION)
        deprecation = deprecation_for(request.url.path)
        if deprecation is not None:
            for key, value in deprecation.headers().items():
                response.headers.setdefault(key, value)
        return response


class ConsoleStaticFiles(StaticFiles):
    """Serve the static export, including link-prefetch RSC payloads.

    Next's static export writes page RSC payloads as index.txt. Some builds
    still request a page-specific .txt name during prefetch; falling back to the
    directory's index.txt avoids noisy 404s without inventing content.
    """

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and path.endswith(".txt"):
                directory = Path(self.directory) / Path(path).parent
                candidate = directory / "index.txt"
                try:
                    candidate.resolve().relative_to(Path(self.directory).resolve())
                except ValueError:
                    raise exc from None
                if candidate.is_file():
                    return FileResponse(candidate, media_type="text/plain; charset=utf-8")
            raise


class TelemetryMiddleware(BaseHTTPMiddleware):
    """Create one root span and correlation id per API or MCP request."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not (path.startswith("/api/") or path == "/mcp" or path.startswith("/mcp/")):
            return await call_next(request)
        supplied = request.headers.get("x-correlation-id")
        trace = telemetry.normalize_trace_id(request.headers.get("traceparent"))
        if path in LOW_SIGNAL_PATHS and not supplied and not trace:
            return await call_next(request)
        correlation_id = supplied or trace or telemetry.new_trace_id()
        actor_type = "SYSTEM"
        actor_name = None
        agent_id = None
        component = "mcp" if path.startswith("/mcp") else "http"

        with (
            telemetry.correlation(correlation_id),
            telemetry.span(
                f"{request.method} {path}",
                component=component,
                kind="server",
                trace_id=trace or telemetry.new_trace_id(),
                correlation_id=correlation_id,
                attributes={
                    "http.method": request.method,
                    "http.route": path,
                    "http.target": path,
                },
            ) as span_state,
        ):
            try:
                response = await call_next(request)
            except Exception:
                span_state["status"] = "ERROR"
                raise
            agent = getattr(request.state, "agent", None)
            if agent is not None:
                actor_type = "AGENT"
                actor_name = getattr(agent, "name", None)
                agent_id = getattr(agent, "id", None)
                span_state["actor_type"] = actor_type
                span_state["actor_name"] = actor_name
                span_state["agent_id"] = agent_id
                span_state["attributes"]["agent.name"] = actor_name
                span_state["attributes"]["agent.id"] = agent_id
            span_state["attributes"]["http.status_code"] = response.status_code
            if response.status_code >= 500:
                span_state["status"] = "ERROR"
            response.headers.setdefault("X-Correlation-Id", correlation_id)
            current_trace = telemetry.current_trace_id()
            current_span = telemetry.current_span_id()
            if current_trace and current_span:
                response.headers.setdefault(
                    "traceparent", telemetry.traceparent(current_trace, current_span)
                )
            return response


class RSCPrefetchFallbackMiddleware(BaseHTTPMiddleware):
    """Fallback for Next static-export link prefetch payloads."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if response.status_code != 404 or not request.url.path.endswith(".txt"):
            return response
        state: AppState = request.app.state.servermind
        frontend = state.paths.frontend_dist
        if frontend is None:
            return response
        relative = request.url.path.lstrip("/")
        candidate = (frontend / Path(relative).parent / "index.txt").resolve()
        try:
            candidate.relative_to(frontend.resolve())
        except ValueError:
            return response
        if candidate.is_file():
            return FileResponse(candidate, media_type="text/plain; charset=utf-8")
        return response


class MCPAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/mcp"):
            return await call_next(request)
        # Mounted MCP apps are happiest with the trailing slash. Normalize the
        # bare endpoint here so clients that use /mcp work without a redirect.
        if request.scope.get("path") == "/mcp":
            request.scope["path"] = "/mcp/"
            request.scope["raw_path"] = b"/mcp/"
        state: AppState = request.app.state.servermind
        if not state.config.mcp_enabled or not state.settings.get("mcp_enabled", True):
            return JSONResponse(
                status_code=503,
                content={
                    "error": {"code": "MCP_DISABLED", "message": "MCP is disabled", "details": {}}
                },
            )
        authorization = request.headers.get("authorization")
        token = None
        if authorization:
            token = authorization.removeprefix("Bearer ").removeprefix("bearer ").strip()
        if not token and request.method == "GET":
            token = request.query_params.get("api_key")
        try:
            agent = state.agents.authenticate(
                token,
                ip=request.client.host if request.client else "127.0.0.1",
                rate_limit=int(state.settings.get("agent_rate_limit_per_minute", 600)),
            )
        except AppError as exc:
            return JSONResponse(status_code=exc.status_code, content=exc.to_dict())
        request.state.agent = agent
        from servermind.mcp.request_context import reset_current_agent, set_current_agent

        context_token = set_current_agent(agent)
        try:
            if request.method == "POST" and request.url.path.startswith("/mcp"):
                try:
                    async with state.budget.slot(
                        agent.id, state.concurrency_limit(agent)
                    ):
                        return await call_next(request)
                except AppError as exc:
                    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())
            return await call_next(request)
        finally:
            reset_current_agent(context_token)


def create_app(config: RuntimeConfig | None = None) -> FastAPI:
    config = config or RuntimeConfig.from_env()
    state = AppState(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(
            level=getattr(logging, config.log_level, logging.INFO),
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
        await state.start()
        try:
            async with state.mcp.session_manager.run():
                yield
        finally:
            await state.stop()

    app = FastAPI(
        title="ServerMind",
        version=__version__,
        description="Local-first SSH control plane and MCP gateway",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.servermind = state

    app.add_middleware(HostValidationMiddleware)
    app.add_middleware(OriginGuardMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(ApiVersionMiddleware)
    app.add_middleware(TelemetryMiddleware)
    app.add_middleware(RSCPrefetchFallbackMiddleware)
    app.add_middleware(MCPAuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$|^app://servermind$",
        allow_origins=[config.dev_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-ServerMind-Token",
            "X-Requested-With",
            "Mcp-Session-Id",
            "MCP-Protocol-Version",
        ],
        expose_headers=["Mcp-Session-Id", "MCP-Protocol-Version"],
    )

    from servermind.api.router import api_router
    from servermind.api.routes.observability import public_router as metrics_router
    from servermind.api.ws import ws_router

    app.include_router(api_router, prefix="/api/v1")
    app.include_router(metrics_router)
    app.include_router(ws_router)
    app.mount("/mcp", state.mcp_app)

    frontend = state.paths.frontend_dist
    if frontend and frontend.exists():
        # Windows registry MIME mappings can serve .js as text/plain, which
        # browsers refuse to execute. Pin the asset types the console needs.
        mimetypes.add_type("text/javascript", ".js")
        mimetypes.add_type("text/javascript", ".mjs")
        mimetypes.add_type("text/css", ".css")
        mimetypes.add_type("application/json", ".json")
        mimetypes.add_type("application/wasm", ".wasm")
        mimetypes.add_type("image/svg+xml", ".svg")
        mimetypes.add_type("font/woff2", ".woff2")
        mimetypes.add_type("font/woff", ".woff")
        app.mount("/", ConsoleStaticFiles(directory=str(frontend), html=True), name="console")
    else:

        @app.get("/", include_in_schema=False)
        async def root() -> dict[str, Any]:
            return {
                "name": "ServerMind",
                "version": __version__,
                "message": (
                    "Backend is running. Build the console with 'cd frontend && npm run build', "
                    "or run 'npm run dev' on port 17435 during development."
                ),
                "api": "/api/v1",
                "mcp": "/mcp",
                "health": "/api/v1/health",
            }

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, exc: RequestValidationError):
        violations = exc.errors()
        message = "Request validation failed"
        if violations:
            first = violations[0]
            field = ".".join(
                str(part) for part in first.get("loc", ()) if part not in {"body", "query", "path"}
            )
            reason = first.get("msg") or "invalid value"
            message = f"{message}: {field}: {reason}" if field else f"{message}: {reason}"
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": message,
                    "details": {"violations": violations},
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled request error")
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An internal error occurred",
                    "details": {"type": type(exc).__name__},
                }
            },
        )

    return app


def default_app() -> FastAPI:
    return create_app()
