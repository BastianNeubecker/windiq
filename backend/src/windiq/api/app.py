"""FastAPI application factory (``uvicorn windiq.api.app:create_app --factory``)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from windiq.api.routes import api_router, ops_router
from windiq.config import Settings, get_settings
from windiq.db.session import make_engine, make_session_factory
from windiq.logging import configure_logging
from windiq.observability import init_sentry

__all__ = ["create_app"]

_log = structlog.get_logger(__name__)

DESCRIPTION = """
Live annual energy yield (AEP) of a planned wind turbine, computed from met-mast
measurements. Values are recomputed whenever measurements or master data change;
the API always serves the latest good calculation and flags it as `stale` when the
upstream source could not be synced recently.

Units: energy MWh, power kW, speed m/s, fractions 0..1, timestamps ISO 8601 UTC.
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
        configure_logging(settings.log_level, secrets=settings.secret_values())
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

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET"],
            allow_headers=["*"],
        )

    @app.exception_handler(DBAPIError)
    async def _database_error(_request: Request, exc: DBAPIError) -> JSONResponse:
        _log.error("database_error", error=type(exc.orig).__name__ if exc.orig else str(exc))
        return JSONResponse({"detail": "database unavailable"}, status_code=503)

    app.include_router(api_router)
    app.include_router(ops_router)
    return app
