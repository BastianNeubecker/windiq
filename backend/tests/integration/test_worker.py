"""Worker loop: heartbeats, failure handling, backoff and graceful stop."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.fakes import FakeSource, rows
from windiq.core import GapPolicy
from windiq.db.models import IngestRun
from windiq.ingest import WORKER_LOCK_KEY
from windiq.worker import (
    CycleReport,
    Heartbeat,
    ShutdownRequestedError,
    Worker,
    interruptible_sleep,
    make_cycle,
)

HEARTBEAT = "https://hc.example/ping/abc-123"
OK = CycleReport(run_id=1, ingest_status="ok", calculation_status="unchanged", calculation_id=1)


class Pings:
    def __init__(self, status: int = 200) -> None:
        self.urls: list[str] = []
        self.status = status

    def heartbeat(self) -> Heartbeat:
        def handler(request: httpx.Request) -> httpx.Response:
            self.urls.append(str(request.url))
            return httpx.Response(self.status)

        return Heartbeat(HEARTBEAT, client=httpx.Client(transport=httpx.MockTransport(handler)))


def scripted(*outcomes: CycleReport | Exception) -> Callable[[], CycleReport]:
    queue = list(outcomes)

    def cycle() -> CycleReport:
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return cycle


def test_loop_survives_failures_and_pings_heartbeat() -> None:
    pings = Pings()
    worker = Worker(
        scripted(RuntimeError("boom"), ValueError("bad data"), OK),
        interval_seconds=0.01,
        heartbeat=pings.heartbeat(),
        backoff_base_seconds=0.001,
    )

    worker.run(max_cycles=3)

    assert worker.cycles == 3
    assert worker.consecutive_failures == 0
    assert pings.urls == [f"{HEARTBEAT}/fail", f"{HEARTBEAT}/fail", HEARTBEAT]


def test_backoff_grows_and_is_capped_at_interval() -> None:
    worker = Worker(scripted(), interval_seconds=60, backoff_base_seconds=15)
    pauses = []
    for failures in range(5):
        worker.consecutive_failures = failures
        pauses.append(worker.next_pause())
    assert pauses == [60, 15, 30, 60, 60]


def test_heartbeat_errors_do_not_break_the_loop() -> None:
    pings = Pings(status=500)
    worker = Worker(scripted(OK), interval_seconds=0.01, heartbeat=pings.heartbeat())
    assert worker.run_once() is True
    assert pings.urls == [HEARTBEAT]


def test_heartbeat_disabled_without_url() -> None:
    called: list[httpx.Request] = []
    beat = Heartbeat(None, client=httpx.Client(transport=httpx.MockTransport(called.append)))  # type: ignore[arg-type]
    beat.success()
    beat.failure()
    assert called == []


def test_stop_ends_the_loop_during_the_pause() -> None:
    worker = Worker(lambda: OK, interval_seconds=3600)
    thread = threading.Thread(target=worker.run)
    thread.start()
    while worker.cycles == 0:
        threading.Event().wait(0.001)
    worker.stop()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert worker.cycles == 1


@pytest.mark.db
def test_cycle_records_calculation_outcome(factory: sessionmaker[Session]) -> None:
    source = FakeSource(measurements=rows(24))
    cycle = make_cycle(factory, source, GapPolicy.EXTRAPOLATE)

    first = cycle()
    second = cycle()

    assert (first.calculation_status, second.calculation_status) == ("created", "unchanged")
    with factory() as s:
        recorded = s.scalars(select(IngestRun).order_by(IngestRun.id)).all()
    assert [r.calculation_status for r in recorded] == ["created", "unchanged"]
    assert recorded[0].calculation_id == first.calculation_id


@pytest.mark.db
def test_cycle_records_failed_calculation(factory: sessionmaker[Session]) -> None:
    source = FakeSource(measurements=rows(24))
    source.turbine = {**source.turbine, "cut_in_wind_speed_ms": 30}  # violates core invariants
    cycle = make_cycle(factory, source, GapPolicy.EXTRAPOLATE)

    worker = Worker(cycle, interval_seconds=0.01)
    assert worker.run_once() is False

    with factory() as s:
        run = s.scalars(select(IngestRun)).one()
    assert run.status == "ok"
    assert run.calculation_status == "failed"
    assert run.calculation_error is not None
    assert "InvalidInputError" in run.calculation_error


def test_interruptible_sleep_raises_once_stopping() -> None:
    stop = threading.Event()
    sleep = interruptible_sleep(stop)
    sleep(0.001)  # not stopping: a normal short sleep
    threading.Timer(0.05, stop.set).start()
    started = time.monotonic()
    with pytest.raises(ShutdownRequestedError):
        sleep(60)
    assert time.monotonic() - started < 5


def test_interrupted_cycle_is_not_a_failure() -> None:
    stop = threading.Event()
    pings = Pings()

    def cycle() -> CycleReport:
        stop.set()
        raise ShutdownRequestedError("worker is shutting down")

    worker = Worker(cycle, interval_seconds=60, heartbeat=pings.heartbeat(), stop_event=stop)
    worker.run()
    assert worker.cycles == 1
    assert worker.consecutive_failures == 0
    assert pings.urls == []


@pytest.mark.db
def test_first_cycle_reconciles_then_incremental(factory: sessionmaker[Session]) -> None:
    source = FakeSource(measurements=rows(24))
    cycle = make_cycle(factory, source, GapPolicy.EXTRAPOLATE)
    cycle()
    cycle()
    restarted = make_cycle(factory, source, GapPolicy.EXTRAPOLATE)  # new process
    restarted()
    with factory() as s:
        recorded = s.scalars(select(IngestRun).order_by(IngestRun.id)).all()
    assert [(r.sync_mode, r.trigger) for r in recorded] == [
        ("full", "initial"),
        ("incremental", "worker"),
        ("full", "reconcile"),
    ]


@pytest.mark.db
def test_cycle_is_skipped_while_another_worker_holds_the_lock(
    factory: sessionmaker[Session], engine: Engine
) -> None:
    source = FakeSource(measurements=rows(24))
    cycle = make_cycle(factory, source, GapPolicy.EXTRAPOLATE)
    with engine.connect() as other_worker:
        other_worker.execute(text("SELECT pg_advisory_lock(:k)"), {"k": WORKER_LOCK_KEY})
        report = cycle()
        other_worker.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": WORKER_LOCK_KEY})

    assert report.ingest_status == "skipped"
    assert report.run_id is None
    assert source.calls == []
    with factory() as s:
        assert s.scalars(select(IngestRun)).all() == []

    assert cycle().ingest_status == "ok"


@pytest.mark.db
def test_cycle_fails_orphaned_runs_under_the_lock(factory: sessionmaker[Session]) -> None:
    with factory() as s, s.begin():
        s.add(IngestRun(started_at=datetime.now(UTC), status="running", trigger="worker"))
    make_cycle(factory, FakeSource(measurements=rows(24)), GapPolicy.EXTRAPOLATE)()
    with factory() as s:
        statuses = [r.status for r in s.scalars(select(IngestRun).order_by(IngestRun.id))]
    assert statuses == ["failed", "ok"]
