"""HTTP endpoints. Every yield endpoint serves the latest stored calculation."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session, sessionmaker

from windiq.api import schemas
from windiq.api.health import (
    CONSECUTIVE_FAILURES_DEGRADED,
    ERROR_WINDOW,
    MEASUREMENT_AGE_DEGRADED,
    MIN_COVERAGE_FOR_EXTRAPOLATION,
    NO_SUCCESS_DOWN,
    STALE_AFTER,
    Health,
    assess_health,
    count_runs,
)
from windiq.core.models import VALID_FLAGS, QualityFlag
from windiq.db.models import Calculation, IngestRun, MasterDataSnapshot, Measurement
from windiq.db.session import check_database
from windiq.ingest.service import MAX_ERROR_MESSAGE_LENGTH
from windiq.logging import scrub_text
from windiq.sources.base import RawMast, RawSite, RawTurbine

__all__ = [
    "DEFAULT_MEASUREMENT_SPAN",
    "MAX_MEASUREMENT_ROWS",
    "MAX_MEASUREMENT_SPAN",
    "MAX_RUNS_LIMIT",
    "api_router",
    "ops_router",
]

MAX_MEASUREMENT_SPAN = timedelta(days=31)
"""Upper bound for ``/measurements`` (one month of hourly values, about 90 KB of JSON).
The frontend does not use this endpoint; longer exports page through it month by month."""

MAX_MEASUREMENT_ROWS = int(MAX_MEASUREMENT_SPAN.total_seconds() // 3600) + 48
"""Hard row cap for ``/measurements`` (one row per hour plus slack), whatever the data."""

DEFAULT_MEASUREMENT_SPAN = timedelta(days=7)
MAX_LIST_LIMIT = 1000
MAX_RUNS_LIMIT = 100
DEFAULT_RUNS_LIMIT = 20

_NO_CALCULATION = "no calculation available yet; the first sync may still be running"
_VALID = sorted(f.value for f in VALID_FLAGS)

api_router = APIRouter(prefix="/api/v1", tags=["yield"])
ops_router = APIRouter(tags=["operations"])


def get_session(request: Request) -> Iterator[Session]:
    """One read-only session per request."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def get_now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.clock
    return clock()


SessionDep = Annotated[Session, Depends(get_session)]
NowDep = Annotated[datetime, Depends(get_now)]


class _Served:
    """Latest calculation plus health, loaded once per request."""

    def __init__(self, session: Session, now: datetime) -> None:
        self.health: Health = assess_health(session, now)
        calc = self.health.calculation
        if calc is None:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, _NO_CALCULATION, headers={"Retry-After": "60"}
            )
        self.calc: Calculation = calc
        self.session = session

    @property
    def result(self) -> dict[str, Any]:
        return self.calc.result

    def meta(self) -> dict[str, Any]:
        c = self.calc
        return {
            "calculation_id": c.id,
            "computed_at": c.computed_at,
            "cause": c.cause,
            "window_start": c.window_start,
            "window_end": c.window_end,
            "gap_policy": c.gap_policy,
            "master_versions": c.master_versions,
            "stale": self.health.stale,
            "stale_since": self.health.stale_since,
        }

    def snapshot(self, entity: str) -> dict[str, Any]:
        snap_id = self.calc.master_versions[entity]["snapshot_id"]
        snap = self.session.get(MasterDataSnapshot, snap_id)
        if snap is None:  # pragma: no cover - FK-like invariant
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "master data missing")
        return snap.payload


def served(session: SessionDep, now: NowDep) -> _Served:
    return _Served(session, now)


ServedDep = Annotated[_Served, Depends(served)]
_NO_CALC_RESPONSE: dict[int | str, dict[str, Any]] = {503: {"description": _NO_CALCULATION}}


@api_router.get(
    "/yield",
    response_model=schemas.YieldResponse,
    summary="Current annual energy yield (P50/P90)",
    responses=_NO_CALC_RESPONSE,
)
def get_yield(s: ServedDep) -> dict[str, Any]:
    """Headline P50/P90, loss chain, all three gap policies with the gap-fill breakdown,
    uncertainty and provenance."""
    r = s.result
    site = RawSite.model_validate(s.snapshot("site"))
    turbine = RawTurbine.model_validate(s.snapshot("turbine"))
    mast = RawMast.model_validate(s.snapshot("mast"))
    return {
        **s.meta(),
        **{k: r[k] for k in schemas.YieldResponse.model_fields if k in r},
        "p50_mwh": s.calc.p50,
        "p90_mwh": s.calc.p90,
        "shear_exponent": site.shear_exponent,
        "losses": site.losses.model_dump(),
        "uncertainty": site.uncertainty,
        "measurement_height_m": mast.measurement_height_m,
        "hub_height_m": turbine.hub_height_m,
        "rated_power_kw": turbine.rated_power_kw,
        "delta_p50_mwh": s.calc.delta_p50,
        "delta_p90_mwh": s.calc.delta_p90,
        "previous_calculation_id": s.calc.previous_id,
    }


@api_router.get(
    "/yield/monthly",
    response_model=schemas.MonthlyResponse,
    summary="Gross measured and filled energy per month",
    responses=_NO_CALC_RESPONSE,
)
def get_monthly(s: ServedDep) -> dict[str, Any]:
    """Per UTC calendar month inside the window: valid hours, gross measured energy and the
    gap hours/energy added by the fill policy."""
    return {**s.meta(), "months": s.result["monthly"]}


@api_router.get(
    "/yield/power-curve",
    response_model=schemas.PowerCurveResponse,
    summary="Power curve and wind speed distribution",
    responses=_NO_CALC_RESPONSE,
)
def get_power_curve(s: ServedDep) -> dict[str, Any]:
    """Turbine power curve with frequency and energy per 1 m/s hub-height speed bin."""
    turbine = RawTurbine.model_validate(s.snapshot("turbine"))
    return {
        **s.meta(),
        "rated_power_kw": turbine.rated_power_kw,
        "hub_height_m": turbine.hub_height_m,
        "cut_in_ms": turbine.cut_in_wind_speed_ms,
        "cut_out_ms": turbine.cut_out_wind_speed_ms,
        "curve": sorted(
            (p.model_dump() for p in turbine.power_curve), key=lambda p: p["wind_speed_ms"]
        ),
        "bins": s.result["bins"],
    }


@api_router.get(
    "/yield/wind-rose",
    response_model=schemas.WindRoseResponse,
    summary="Wind rose",
    responses=_NO_CALC_RESPONSE,
)
def get_wind_rose(s: ServedDep) -> dict[str, Any]:
    """Frequency, energy and mean hub-height speed per 30 degree sector."""
    return {**s.meta(), "sectors": s.result["wind_rose"]}


@api_router.get(
    "/quality",
    response_model=schemas.QualityResponse,
    summary="Data quality of the calculation window",
    responses=_NO_CALC_RESPONSE,
)
def get_quality(s: ServedDep) -> dict[str, Any]:
    """Counts per quality flag, a cleaning funnel and a per-day grid for a calendar view.

    The day grid reflects the current measurements inside the window of the served
    calculation.
    """
    r = s.result
    start, end = s.calc.window_start, s.calc.window_end
    day = func.date(func.timezone("UTC", Measurement.ts_utc))
    valid = Measurement.quality_flag.in_(_VALID)
    rows = s.session.execute(
        select(
            day,
            func.count(),
            func.sum(valid.cast(Integer)),
            func.count().filter(Measurement.version > 1),
        )
        .where(Measurement.ts_utc >= start, Measurement.ts_utc < end)
        .group_by(day)
    ).all()
    present = {d: (int(n), int(v or 0), int(c)) for d, n, v, c in rows}
    days = []
    for d, expected in _days_in_window(start, end):
        n, v, c = present.get(d, (0, 0, 0))
        days.append(
            {
                "date": d,
                "expected_hours": expected,
                "valid": v,
                "invalid": n - v,
                "missing": max(0, expected - n),
                "corrected": c,
            }
        )
    hours_present = int(r["hours_present"])
    valid_hours = int(r["valid_hours"])
    return {
        **s.meta(),
        "flag_counts": r["flag_counts"],
        "valid_flags": _VALID,
        "funnel": {
            "hours_in_window": r["hours_in_window"],
            "hours_present": hours_present,
            "hours_missing": int(r["hours_in_window"]) - hours_present,
            "duplicates_resolved": r["duplicates_resolved"],
            "invalid_hours": hours_present - valid_hours,
            "valid_hours": valid_hours,
        },
        "days": days,
    }


def _days_in_window(start: datetime, end: datetime) -> Iterator[tuple[date, int]]:
    cursor = start.astimezone(UTC)
    end = end.astimezone(UTC)
    while cursor < end:
        next_day = datetime.combine(cursor.date() + timedelta(days=1), datetime.min.time(), UTC)
        stop = min(next_day, end)
        yield cursor.date(), int((stop - cursor).total_seconds() // 3600)
        cursor = stop


LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIST_LIMIT, description="Maximum entries")]


@api_router.get(
    "/history", response_model=schemas.HistoryResponse, summary="P50/P90 over all snapshots"
)
def get_history(session: SessionDep, limit: LimitQuery = 500) -> dict[str, Any]:
    """The most recent ``limit`` snapshots, oldest first."""
    calcs = list(session.scalars(select(Calculation).order_by(Calculation.id.desc()).limit(limit)))
    return {
        "points": [
            {
                "calculation_id": c.id,
                "computed_at": c.computed_at,
                "p50_mwh": c.p50,
                "p90_mwh": c.p90,
                "gross_mwh": c.gross,
                "net_mwh": c.net,
                "coverage": c.coverage,
            }
            for c in reversed(calcs)
        ]
    }


@api_router.get(
    "/changelog",
    response_model=schemas.ChangelogResponse,
    summary="Snapshots with cause and delta",
)
def get_changelog(session: SessionDep, limit: LimitQuery = 50) -> dict[str, Any]:
    """Why each snapshot was computed and how P50/P90 moved, newest first."""
    calcs = session.scalars(select(Calculation).order_by(Calculation.id.desc()).limit(limit))
    return {
        "entries": [
            {
                "calculation_id": c.id,
                "computed_at": c.computed_at,
                "cause": c.cause,
                "causes": c.cause_details.get("causes", [c.cause]),
                "details": {k: v for k, v in c.cause_details.items() if k != "causes"},
                "p50_mwh": c.p50,
                "p90_mwh": c.p90,
                "delta_p50_mwh": c.delta_p50,
                "delta_p90_mwh": c.delta_p90,
                "previous_calculation_id": c.previous_id,
                "master_versions": c.master_versions,
            }
            for c in calcs
        ]
    }


@api_router.get(
    "/measurements",
    response_model=schemas.MeasurementsResponse,
    response_model_by_alias=True,
    summary="Cleaned hourly measurements",
)
def get_measurements(
    session: SessionDep,
    from_: Annotated[
        datetime | None,
        Query(alias="from", description="Start (inclusive, ISO 8601 with offset)"),
    ] = None,
    to: Annotated[
        datetime | None, Query(description="End (exclusive, ISO 8601 with offset)")
    ] = None,
) -> dict[str, Any]:
    """Hourly values in ``[from, to)``, at most 31 days. Defaults to the last 7 days of data.

    Rate-limited more strictly than the other endpoints (see the API description)."""
    for name, value in (("from", from_), ("to", to)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(422, f"'{name}' needs a UTC offset")
    if to is None:
        latest = session.scalar(
            select(func.max(Measurement.ts_utc)).where(
                Measurement.quality_flag != QualityFlag.FUTURE_TIMESTAMP.value
            )
        )
        to = (latest + timedelta(hours=1)) if latest else datetime.now(UTC)
    if from_ is None:
        from_ = to - DEFAULT_MEASUREMENT_SPAN
    if from_ >= to:
        raise HTTPException(422, "'from' must be before 'to'")
    if to - from_ > MAX_MEASUREMENT_SPAN:
        raise HTTPException(422, f"range exceeds {MAX_MEASUREMENT_SPAN.days} days")
    rows = session.scalars(
        select(Measurement)
        .where(Measurement.ts_utc >= from_, Measurement.ts_utc < to)
        .order_by(Measurement.ts_utc)
        .limit(MAX_MEASUREMENT_ROWS)
    ).all()
    return {
        "from": from_,
        "to": to,
        "count": len(rows),
        "items": [
            {
                "ts_utc": m.ts_utc,
                "wind_speed_ms": m.wind_speed_ms,
                "wind_direction_deg": m.wind_direction_deg,
                "quality_flag": m.quality_flag,
                "valid": m.quality_flag in _VALID,
                "version": m.version,
            }
            for m in rows
        ],
    }


_THRESHOLDS = {
    "measurement_age_degraded_s": MEASUREMENT_AGE_DEGRADED.total_seconds(),
    "consecutive_failures_degraded": CONSECUTIVE_FAILURES_DEGRADED,
    "no_success_down_s": NO_SUCCESS_DOWN.total_seconds(),
    "stale_after_s": STALE_AFTER.total_seconds(),
    "min_coverage_for_extrapolation": MIN_COVERAGE_FOR_EXTRAPOLATION,
}


@api_router.get(
    "/status",
    response_model=schemas.StatusResponse,
    summary="Operational status (ok | degraded | down)",
    tags=["operations"],
    responses={503: {"model": schemas.StatusResponse, "description": "Database unavailable"}},
)
def get_status(request: Request, response: Response, now: NowDep) -> dict[str, Any]:
    """Sync and calculation health with reasons. HTTP 503 only if the database is down."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    try:
        with factory() as session:
            h = assess_health(session, now)
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "down",
            "reasons": ["database unavailable"],
            "checked_at": now,
            "database": "unavailable",
            "thresholds": _THRESHOLDS,
            "version": request.app.state.release,
        }
    calc = h.calculation
    newest = h.newest_measurement_at
    return {
        "status": h.state,
        "reasons": h.reasons,
        "checked_at": now,
        "database": "ok",
        "last_run": _run_summary(h),
        "last_successful_run_at": h.last_success.finished_at if h.last_success else None,
        "consecutive_failures": h.consecutive_failures,
        "newest_measurement_at": newest,
        "newest_measurement_age_s": (now - newest).total_seconds() if newest else None,
        "runs_24h": h.runs_24h,
        "failed_runs_24h": h.failed_runs_24h,
        "http_requests_24h": h.http_requests_24h,
        "error_rate_24h": h.error_rate_24h,
        "retries_24h": h.retries_24h,
        "calculation_id": calc.id if calc else None,
        "calculation_computed_at": calc.computed_at if calc else None,
        "calculation_age_s": (now - calc.computed_at).total_seconds() if calc else None,
        "stale": h.stale,
        "stale_since": h.stale_since,
        "thresholds": _THRESHOLDS,
        "version": request.app.state.release,
    }


def _run_summary(h: Health) -> dict[str, Any] | None:
    return _serialize_run(h.last_run) if h.last_run is not None else None


_RUN_COLUMNS = tuple(
    c
    for c in schemas.RunSummary.model_fields
    if c not in {"duration_s", "error_message", "calculation_error"}
)


def _serialize_run(run: IngestRun) -> dict[str, Any]:
    """Shared by ``/status`` (``last_run``) and ``/runs``; error texts are masked again."""
    out = {c: getattr(run, c) for c in _RUN_COLUMNS}
    out["duration_s"] = (
        (run.finished_at - run.started_at).total_seconds() if run.finished_at else None
    )
    out["error_message"] = _safe_error(run.error_message)
    out["calculation_error"] = _safe_error(run.calculation_error)
    return out


def _safe_error(message: str | None) -> str | None:
    # Written truncated by the worker; mask secrets here too in case one slipped into an
    # upstream exception text (defence in depth: this column is served publicly).
    # Runs recorded before statement errors were shortened can still hold the SQL and its
    # parameters ("...\n[SQL: ...]"): cut those off as well.
    if message is None:
        return None
    message = message.split("\n[SQL:", 1)[0]
    return scrub_text(message)[:MAX_ERROR_MESSAGE_LENGTH]


@api_router.get(
    "/runs",
    response_model=schemas.RunsResponse,
    summary="Recent worker cycles",
    tags=["operations"],
)
def get_runs(
    session: SessionDep,
    now: NowDep,
    limit: Annotated[
        int, Query(ge=1, le=MAX_RUNS_LIMIT, description="Maximum runs to return")
    ] = DEFAULT_RUNS_LIMIT,
) -> dict[str, Any]:
    """The most recent ``limit`` ingest runs (newest first, including a running one) and
    totals over the finished runs of the last 24 h, on the same basis as ``/status``."""
    runs = session.scalars(
        select(IngestRun).order_by(IngestRun.started_at.desc(), IngestRun.id.desc()).limit(limit)
    )
    since = now - ERROR_WINDOW
    counters = count_runs(session, since)
    new_calculations = session.scalar(
        select(func.count(Calculation.id)).where(Calculation.computed_at >= since)
    )
    return {
        "items": [_serialize_run(r) for r in runs],
        "summary_24h": {
            "runs": counters.runs,
            "failed": counters.failed,
            "http_requests": counters.http_requests,
            "http_errors": counters.http_errors,
            "retries": counters.retries,
            "new_calculations": int(new_calculations or 0),
        },
    }


@ops_router.get("/healthz", response_model=schemas.Liveness, summary="Liveness")
def healthz(request: Request) -> dict[str, str]:
    """The process is up. Does not touch the database. Reports the deployed release."""
    return {"status": "ok", "version": request.app.state.release}


@ops_router.get(
    "/readyz",
    response_model=schemas.Readiness,
    summary="Readiness",
    responses={503: {"model": schemas.Readiness}},
)
def readyz(request: Request, response: Response) -> dict[str, str]:
    """Ready when the database answers."""
    if check_database(request.app.state.engine):
        return {"status": "ready", "database": "ok"}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "unavailable", "database": "unavailable"}
