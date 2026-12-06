"""Background worker: ``python -m windiq.worker``.

Every ``SYNC_INTERVAL_SECONDS`` it runs one cycle (ingest, then calculation). A failed
cycle is logged, reported to the heartbeat ``/fail`` URL and retried after an
exponentially growing pause capped at the interval; the loop itself never dies on a
failed cycle. SIGTERM/SIGINT stop the loop: HTTP retry/throttle sleeps are interrupted
(the run is recorded as failed, nothing is half-written) and the process exits.

Cycles are serialised across processes with a PostgreSQL advisory lock; a second
worker skips its cycle while another one holds it. The first cycle of a process is a
full reconciliation sync, later ones are incremental with a periodic reconciliation.

Liveness for container healthchecks: the loop writes a deadline (epoch seconds) to
``LIVENESS_FILE`` before every cycle and before every pause; ``python -m windiq.worker
--check`` exits 0 only while that deadline lies in the future. A crashed, crash-looping
or hung worker therefore turns unhealthy without touching the database or the network.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import FrameType

import httpx
import structlog
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from windiq.calc import run_calculation
from windiq.config import Settings, get_settings
from windiq.core import GapPolicy
from windiq.db.models import IngestRun
from windiq.db.session import make_engine, make_session_factory
from windiq.ingest import FULL_RESYNC_INTERVAL, fail_orphaned_runs, run_ingest, worker_lock
from windiq.ingest.service import MAX_ERROR_MESSAGE_LENGTH, public_error_message
from windiq.logging import configure_logging, scrub_text
from windiq.observability import init_sentry
from windiq.sources import MeasurementSource, WindIQApiClient

__all__ = [
    "FAILURE_BACKOFF_BASE_SECONDS",
    "HEARTBEAT_TIMEOUT_SECONDS",
    "LIVENESS_CYCLE_BUDGET_SECONDS",
    "LIVENESS_FILE",
    "CycleReport",
    "Heartbeat",
    "Liveness",
    "ShutdownRequestedError",
    "Worker",
    "interruptible_sleep",
    "main",
    "make_cycle",
]

_log = structlog.get_logger(__name__)

FAILURE_BACKOFF_BASE_SECONDS = 15.0
"""Pause after the first failed cycle; doubles per further failure up to the interval."""

HEARTBEAT_TIMEOUT_SECONDS = 10.0

LIVENESS_FILE = Path("/tmp/windiq-worker.alive")  # noqa: S108 - tmpfs in the container
"""Default liveness file; the container's root filesystem is read-only, /tmp is a tmpfs."""

LIVENESS_CYCLE_BUDGET_SECONDS = 1800.0
"""How long one cycle (a full reconciliation sync included) may take before the worker
counts as hung."""

LIVENESS_PAUSE_GRACE_SECONDS = 60.0
"""Slack on top of a pause before a missed tick counts as dead."""


class ShutdownRequestedError(RuntimeError):
    """Raised from an interrupted sleep once the worker was asked to stop."""


def interruptible_sleep(stop: threading.Event) -> Callable[[float], None]:
    """A ``sleep`` that returns early and raises once ``stop`` is set."""

    def sleep(seconds: float) -> None:
        if stop.wait(seconds):
            raise ShutdownRequestedError("worker is shutting down")

    return sleep


@dataclass(frozen=True, slots=True)
class CycleReport:
    """Outcome of one successful (or skipped) cycle, for logging."""

    run_id: int | None
    ingest_status: str
    calculation_status: str
    calculation_id: int | None


SKIPPED = CycleReport(None, "skipped", "skipped", None)
"""Another worker held the lock, so this cycle did nothing."""


class Heartbeat:
    """Pings a dead-man's-switch URL (e.g. healthchecks.io); errors are logged, not raised."""

    def __init__(self, url: str | None, client: httpx.Client | None = None) -> None:
        self._url = url.rstrip("/") if url else None
        self._client = client or httpx.Client(timeout=HEARTBEAT_TIMEOUT_SECONDS)

    def success(self) -> None:
        self._ping("")

    def failure(self) -> None:
        self._ping("/fail")

    def _ping(self, suffix: str) -> None:
        if self._url is None:
            return
        try:
            self._client.get(self._url + suffix).raise_for_status()
        except httpx.HTTPError as exc:
            _log.warning(
                "heartbeat_failed", kind="fail" if suffix else "ok", error=type(exc).__name__
            )

    def close(self) -> None:
        self._client.close()


class Liveness:
    """Deadline file for the container healthcheck (see module docstring)."""

    def __init__(self, path: Path = LIVENESS_FILE, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self._clock = clock

    def beat(self, within_seconds: float) -> None:
        """Promise the next beat within ``within_seconds``; errors are logged, not raised."""
        deadline = self._clock() + within_seconds
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(f"{deadline:.3f}\n", encoding="ascii")
            tmp.replace(self.path)
        except OSError as exc:
            _log.warning("liveness_write_failed", error=f"{type(exc).__name__}: {exc}")

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def check(self) -> bool:
        """True while the last promised deadline has not passed."""
        try:
            deadline = float(self.path.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return False
        return self._clock() <= deadline


class Worker:
    """Runs ``cycle`` repeatedly until :meth:`stop` is called."""

    def __init__(
        self,
        cycle: Callable[[], CycleReport],
        *,
        interval_seconds: float,
        heartbeat: Heartbeat | None = None,
        backoff_base_seconds: float = FAILURE_BACKOFF_BASE_SECONDS,
        stop_event: threading.Event | None = None,
        liveness: Liveness | None = None,
    ) -> None:
        self._cycle = cycle
        self._liveness = liveness
        self._interval = interval_seconds
        self._heartbeat = heartbeat
        self._backoff_base = backoff_base_seconds
        self._stop = stop_event or threading.Event()
        self.consecutive_failures = 0
        self.cycles = 0

    def stop(self, *_args: object) -> None:
        """Request a graceful stop; the running cycle completes first."""
        if not self._stop.is_set():
            _log.info("worker_stopping")
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def next_pause(self) -> float:
        """Seconds until the next cycle given the current failure streak."""
        if self.consecutive_failures == 0:
            return self._interval
        backoff: float = self._backoff_base * 2.0 ** (self.consecutive_failures - 1)
        return min(self._interval, backoff)

    def run_once(self) -> bool:
        """Run one cycle; return True on success. Never raises for cycle errors."""
        self.cycles += 1
        started = time.monotonic()
        try:
            report = self._cycle()
        except Exception as exc:
            if self._stop.is_set():
                _log.info("cycle_interrupted", error=f"{type(exc).__name__}: {exc}")
                return False
            self.consecutive_failures += 1
            _log.error(
                "cycle_failed",
                error=f"{type(exc).__name__}: {exc}",
                consecutive_failures=self.consecutive_failures,
                duration_s=round(time.monotonic() - started, 2),
                exc_info=True,
            )
            if self._heartbeat:
                self._heartbeat.failure()
            return False
        self.consecutive_failures = 0
        _log.info(
            "cycle_finished",
            run_id=report.run_id,
            ingest_status=report.ingest_status,
            calculation_status=report.calculation_status,
            calculation_id=report.calculation_id,
            duration_s=round(time.monotonic() - started, 2),
        )
        if self._heartbeat:
            self._heartbeat.success()
        return True

    def run(self, max_cycles: int | None = None) -> None:
        """Loop until stopped (or ``max_cycles`` reached)."""
        _log.info("worker_started", interval_s=self._interval)
        try:
            while not self._stop.is_set():
                self._beat(LIVENESS_CYCLE_BUDGET_SECONDS)
                self.run_once()
                if max_cycles is not None and self.cycles >= max_cycles:
                    break
                pause = self.next_pause()
                if self.consecutive_failures:
                    _log.info("worker_backoff", pause_s=pause)
                self._beat(pause + LIVENESS_PAUSE_GRACE_SECONDS)
                self._stop.wait(pause)
        finally:
            if self._liveness:
                self._liveness.clear()
        _log.info("worker_stopped", cycles=self.cycles)

    def _beat(self, within_seconds: float) -> None:
        if self._liveness:
            self._liveness.beat(within_seconds)


def make_cycle(
    factory: sessionmaker[Session],
    source: MeasurementSource,
    gap_policy: GapPolicy,
    *,
    full_resync_interval: timedelta = FULL_RESYNC_INTERVAL,
) -> Callable[[], CycleReport]:
    """Ingest then calculate under the worker lock; the calculation outcome is recorded.

    The first successful cycle is a full reconciliation sync.
    """
    reconciled = False

    def cycle() -> CycleReport:
        nonlocal reconciled
        with worker_lock(factory) as acquired:
            if not acquired:
                _log.info("cycle_skipped", reason="another worker holds the lock")
                return SKIPPED
            orphaned = fail_orphaned_runs(factory, lock_held=True)
            if orphaned:
                _log.warning("orphaned_runs_failed", count=orphaned)
            outcome = run_ingest(
                factory,
                source,
                full_resync_interval=full_resync_interval,
                force_full=not reconciled,
            )
            reconciled = True
            try:
                calc = run_calculation(factory, gap_policy)
            except Exception as exc:
                _record_calculation(
                    factory, outcome.run_id, "failed", None, public_error_message(exc)
                )
                raise
            _record_calculation(factory, outcome.run_id, calc.status, calc.calculation_id, None)
            return CycleReport(outcome.run_id, outcome.status, calc.status, calc.calculation_id)

    return cycle


def _record_calculation(
    factory: sessionmaker[Session],
    run_id: int,
    status: str,
    calculation_id: int | None,
    error: str | None,
) -> None:
    with factory() as session, session.begin():
        session.execute(
            update(IngestRun)
            .where(IngestRun.id == run_id)
            .values(
                calculation_status=status,
                calculation_id=calculation_id,
                calculation_error=(scrub_text(error)[:MAX_ERROR_MESSAGE_LENGTH] if error else None),
            )
        )


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    """Entry point: wire settings, database, source and signals, then loop.

    ``--once`` runs a single cycle and exits non-zero if it failed. ``--check`` is the
    container healthcheck: exit 0 while the running worker's liveness deadline holds.
    """
    parser = argparse.ArgumentParser(prog="python -m windiq.worker")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="run one cycle and exit")
    mode.add_argument(
        "--check", action="store_true", help="healthcheck: is the running worker alive?"
    )
    parser.add_argument("--liveness-file", type=Path, default=LIVENESS_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    liveness = Liveness(args.liveness_file)
    if args.check:
        # No settings, logging or database: must stay cheap and independent of upstreams.
        return 0 if liveness.check() else 1
    settings = settings or get_settings()
    configure_logging(
        settings.log_level, secrets=settings.secret_values(), release=settings.release
    )
    init_sentry(settings, "worker")
    engine = make_engine(settings.database_url.get_secret_value(), pool_size=2)
    factory = make_session_factory(engine)

    heartbeat_url = settings.heartbeat_url.get_secret_value() if settings.heartbeat_url else None
    heartbeat = Heartbeat(heartbeat_url)
    stop = threading.Event()
    with WindIQApiClient.from_settings(settings, sleep=interruptible_sleep(stop)) as source:
        worker = Worker(
            make_cycle(
                factory,
                source,
                GapPolicy(settings.gap_policy),
                full_resync_interval=timedelta(hours=settings.full_resync_interval_hours),
            ),
            interval_seconds=settings.sync_interval_seconds,
            heartbeat=heartbeat,
            stop_event=stop,
            liveness=None if args.once else liveness,
        )

        def _on_signal(signum: int, _frame: FrameType | None) -> None:
            _log.info("signal_received", signal=signal.Signals(signum).name)
            worker.stop()

        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)
        if args.once:
            ok = worker.run_once()
        else:
            worker.run()
            ok = True
    heartbeat.close()
    engine.dispose()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
