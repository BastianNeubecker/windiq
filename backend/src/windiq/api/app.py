"""FastAPI application factory (``uvicorn windiq.api.app:create_app --factory``)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from windiq.api.ratelimit import RateLimit, RateLimitMiddleware
from windiq.api.routes import api_router, ops_router
from windiq.config import Settings, get_settings
from windiq.db.session import make_engine, make_session_factory
from windiq.logging import configure_logging
from windiq.observability import init_sentry

__all__ = ["CACHE_CONTROL", "GZIP_MIN_BYTES", "create_app"]

CACHE_CONTROL = "public, max-age=60"
"""Successful read responses may be cached briefly; data changes at most every sync."""

GZIP_MIN_BYTES = 1024
_UNCACHED_PATHS = frozenset({"/api/v1/status", "/api/v1/runs"})
_RATE_LIMIT_EXEMPT_PATHS = ("/healthz", "/readyz")
_STRICT_RATE_LIMIT_PREFIXES = ("/api/v1/measurements",)

_log = structlog.get_logger(__name__)

DESCRIPTION = """
Live annual energy yield (AEP) of a planned wind turbine, computed from met-mast
measurements. Values are recomputed whenever measurements or master data change;
the API always serves the latest good calculation and flags it as `stale` when the
upstream source could not be synced recently.

Units: energy MWh, power kW, speed m/s, fractions 0..1, timestamps ISO 8601 UTC.

Requests are rate-limited per client IP (HTTP 429 with `Retry-After` when exceeded);
`/api/v1/measurements` has a tighter limit than the other endpoints.
"""


def _now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    clock: Callable[[], datetime] = _now,
    configure_logs: bool = True,
) -> FastAPI:
    """Build the app. ``engine`` and ``clock`` are injectable for tests."""
    settings = settings or get_settings()
    if configure_logs:
        configure_logging(
            settings.log_level, secrets=settings.secret_values(), release=settings.release
        )
    init_sentry(settings, "api")

    app = FastAPI(
        title="WindIQ Yield API",
        version="1.0.0",
        description=DESCRIPTION,
        openapi_tags=[
            {"name": "yield", "description": "Energy yield, distributions and history"},
            {"name": "operations", "description": "Health and sync status"},
        ],
    )
    app.state.engine = engine or make_engine(settings.database_url.get_secret_value())
    app.state.session_factory = make_session_factory(app.state.engine)
    app.state.clock = clock
    app.state.release = settings.release

    app.add_middleware(GZipMiddleware, minimum_size=GZIP_MIN_BYTES)

    @app.middleware("http")
    async def _cache_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if (
            request.method == "GET"
            and response.status_code == 200
            and path.startswith("/api/v1/")
            and path not in _UNCACHED_PATHS
        ):
            response.headers.setdefault("Cache-Control", CACHE_CONTROL)
        else:
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET"],
            allow_headers=["*"],
        )

    if settings.rate_limit_enabled:
        # Added last, so it is the outermost middleware: a rejected request costs nothing.
        app.add_middleware(
            RateLimitMiddleware,
            default=RateLimit(settings.rate_limit_per_minute, settings.rate_limit_burst),
            strict=RateLimit(
                settings.rate_limit_measurements_per_minute,
                settings.rate_limit_measurements_burst,
            ),
            strict_prefixes=_STRICT_RATE_LIMIT_PREFIXES,
            exempt_paths=_RATE_LIMIT_EXEMPT_PATHS,
            exempt_networks=settings.rate_limit_exempt_networks,
        )

    @app.exception_handler(DBAPIError)
    async def _database_error(_request: Request, exc: DBAPIError) -> JSONResponse:
        _log.error("database_error", error=type(exc.orig).__name__ if exc.orig else str(exc))
        return JSONResponse({"detail": "database unavailable"}, status_code=503)

    app.include_router(api_router)
    app.include_router(ops_router)
    return app
