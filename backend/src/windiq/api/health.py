"""Operational health derived from ``ingest_run``, ``measurement`` and ``calculation``.

A cycle counts as successful when the sync finished (``ok``/``partial``) and the
calculation step did not fail. Thresholds are named constants so they are easy to audit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from windiq.core.aep import MIN_COVERAGE_FOR_EXTRAPOLATION
from windiq.core.models import QualityFlag
from windiq.db.models import Calculation, IngestRun, Measurement

__all__ = [
    "CONSECUTIVE_FAILURES_DEGRADED",
    "ERROR_WINDOW",
    "MEASUREMENT_AGE_DEGRADED",
    "MIN_COVERAGE_FOR_EXTRAPOLATION",
    "NO_SUCCESS_DOWN",
    "STALE_AFTER",
    "Health",
    "RunCounters",
    "assess_health",
    "count_runs",
]

MEASUREMENT_AGE_DEGRADED = timedelta(hours=2)
"""Degraded when the newest measurement hour is older than this."""

CONSECUTIVE_FAILURES_DEGRADED = 3
"""Degraded when at least this many cycles failed in a row."""

NO_SUCCESS_DOWN = timedelta(hours=6)
"""Down when no cycle succeeded for this long (or never)."""

STALE_AFTER = timedelta(minutes=30)
"""The served calculation is stale when the last success is older than this."""

ERROR_WINDOW = timedelta(hours=24)
_SUCCESS = ("ok", "partial")


@dataclass(slots=True)
class Health:
    """Everything ``/status`` reports; ``state`` is ok, degraded or down."""

    checked_at: datetime
    state: str = "ok"
    reasons: list[str] = field(default_factory=list)
    last_run: IngestRun | None = None
    last_success: IngestRun | None = None
    consecutive_failures: int = 0
    newest_measurement_at: datetime | None = None
    runs_24h: int = 0
    failed_runs_24h: int = 0
    http_requests_24h: int = 0
    http_errors_24h: int = 0
    retries_24h: int = 0
    calculation: Calculation | None = None
    stale: bool = False
    stale_since: datetime | None = None

    @property
    def error_rate_24h(self) -> float | None:
        """Share of failed HTTP attempts in the last 24 h (None without requests)."""
        if not self.http_requests_24h:
            return None
        return self.http_errors_24h / self.http_requests_24h


@dataclass(frozen=True, slots=True)
class RunCounters:
    """Finished cycles started since some moment, with their HTTP totals."""

    runs: int = 0
    failed: int = 0
    http_requests: int = 0
    http_errors: int = 0
    retries: int = 0


def count_runs(session: Session, since: datetime) -> RunCounters:
    """Aggregate finished cycles with ``started_at >= since`` (one indexed query)."""
    row = session.execute(
        select(
            func.count(IngestRun.id),
            func.count(IngestRun.id).filter(_cycle_failed()),
            func.coalesce(func.sum(IngestRun.http_requests), 0),
            func.coalesce(func.sum(IngestRun.http_errors), 0),
            func.coalesce(func.sum(IngestRun.retries), 0),
        ).where(IngestRun.started_at >= since, IngestRun.status != "running")
    ).one()
    return RunCounters(*(int(v) for v in row))


def _cycle_failed() -> ColumnElement[bool]:
    return or_(IngestRun.status == "failed", IngestRun.calculation_status == "failed")


def assess_health(session: Session, now: datetime) -> Health:
    """Compute health and staleness at ``now`` from the database."""
    health = Health(checked_at=now)
    finished = IngestRun.status != "running"
    health.last_run = session.scalars(
        select(IngestRun).where(finished).order_by(IngestRun.id.desc()).limit(1)
    ).first()
    health.last_success = session.scalars(
        select(IngestRun)
        .where(
            IngestRun.status.in_(_SUCCESS),
            or_(IngestRun.calculation_status.is_(None), IngestRun.calculation_status != "failed"),
        )
        .order_by(IngestRun.id.desc())
        .limit(1)
    ).first()
    after_success = IngestRun.id > (health.last_success.id if health.last_success else 0)
    failed_since_success = (finished, after_success, _cycle_failed())
    health.consecutive_failures = int(
        session.scalar(select(func.count(IngestRun.id)).where(*failed_since_success)) or 0
    )
    first_failure = session.scalars(
        select(IngestRun).where(*failed_since_success).order_by(IngestRun.id).limit(1)
    ).first()
    health.newest_measurement_at = session.scalar(
        select(func.max(Measurement.ts_utc)).where(
            Measurement.quality_flag != QualityFlag.FUTURE_TIMESTAMP.value
        )
    )

    counters = count_runs(session, now - ERROR_WINDOW)
    health.runs_24h = counters.runs
    health.failed_runs_24h = counters.failed
    health.http_requests_24h = counters.http_requests
    health.http_errors_24h = counters.http_errors
    health.retries_24h = counters.retries
    health.calculation = session.scalars(
        select(Calculation).order_by(Calculation.id.desc()).limit(1)
    ).first()

    _staleness(health, first_failure, now)
    _classify(health, now)
    return health


def _staleness(health: Health, first_failure: IngestRun | None, now: datetime) -> None:
    success_at = health.last_success.finished_at if health.last_success else None
    if first_failure is not None:
        health.stale = True
        health.stale_since = first_failure.finished_at or first_failure.started_at
    elif success_at is None or now - success_at > STALE_AFTER:
        health.stale = health.calculation is not None
        if success_at is not None:
            health.stale_since = success_at
        elif health.calculation is not None:
            health.stale_since = health.calculation.computed_at


def _classify(health: Health, now: datetime) -> None:
    down: list[str] = []
    degraded: list[str] = []
    success_at = health.last_success.finished_at if health.last_success else None
    if success_at is None:
        down.append("no successful sync yet")
    elif now - success_at > NO_SUCCESS_DOWN:
        down.append(f"no successful sync for more than {_hours(NO_SUCCESS_DOWN)}")
    if health.calculation is None:
        down.append("no calculation available")
    if health.consecutive_failures >= CONSECUTIVE_FAILURES_DEGRADED:
        degraded.append(f"{health.consecutive_failures} consecutive failed runs")
    newest = health.newest_measurement_at
    if newest is not None and now - newest > MEASUREMENT_AGE_DEGRADED:
        degraded.append(f"newest measurement is older than {_hours(MEASUREMENT_AGE_DEGRADED)}")
    calc = health.calculation
    if calc is not None and calc.coverage < MIN_COVERAGE_FOR_EXTRAPOLATION:
        degraded.append(
            f"coverage {calc.coverage:.1%} is below the "
            f"{MIN_COVERAGE_FOR_EXTRAPOLATION:.0%} minimum for a reliable extrapolation"
        )
    if down:
        health.state, health.reasons = "down", down + degraded
    elif degraded:
        health.state, health.reasons = "degraded", degraded
    else:
        health.state, health.reasons = "ok", []


def _hours(delta: timedelta) -> str:
    return f"{delta.total_seconds() / 3600:g} h"
