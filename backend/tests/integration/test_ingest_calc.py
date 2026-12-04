"""Ingest and calculation against a real PostgreSQL database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker
from structlog.testing import capture_logs

from tests.integration.fakes import START, FakeSource, iso, row, rows, turbine_payload
from windiq.calc import run_calculation
from windiq.calc import service as calc_service
from windiq.core import GapPolicy
from windiq.db.models import (
    Calculation,
    IngestRun,
    MasterDataSnapshot,
    Measurement,
    MeasurementRevision,
)
from windiq.ingest import (
    WATERMARK_OVERLAP,
    WORKER_LOCK_KEY,
    fail_orphaned_runs,
    run_ingest,
    worker_lock,
)
from windiq.ingest.service import _candidate_from_source, _upsert_current
from windiq.sources import RawMeasurement, SourceUnavailableError

pytestmark = pytest.mark.db

Factory = sessionmaker[Session]


def count(factory: Factory, model: type) -> int:
    with factory() as s:
        return int(s.scalar(select(func.count()).select_from(model)) or 0)


def calcs(factory: Factory) -> list[Calculation]:
    with factory() as s:
        return list(s.scalars(select(Calculation).order_by(Calculation.id)))


def runs(factory: Factory) -> list[IngestRun]:
    with factory() as s:
        return list(s.scalars(select(IngestRun).order_by(IngestRun.id)))


def cycle(factory: Factory, source: FakeSource) -> str:
    run_ingest(factory, source)
    return run_calculation(factory, GapPolicy.EXTRAPOLATE).status


@pytest.fixture
def source() -> FakeSource:
    return FakeSource(measurements=rows(72))


def test_backfill_stores_everything(factory: Factory, source: FakeSource) -> None:
    outcome = run_ingest(factory, source)

    assert outcome.sync_mode == "full"
    assert outcome.status == "ok"
    assert (outcome.rows_seen, outcome.rows_new, outcome.rows_revised) == (72, 72, 0)
    assert source.calls == [{"since": None, "updated_since": None}]
    assert count(factory, Measurement) == 72
    assert count(factory, MeasurementRevision) == 72
    assert count(factory, MasterDataSnapshot) == 3
    run = runs(factory)[0]
    assert run.watermark_after == datetime.fromisoformat(source.measurements[-1]["updated_at"])
    assert run.http_requests == 3 + 3  # master data + 3 pages of 25
    assert outcome.master_changes == [
        "mast v1 (initial)",
        "turbine v49 (initial)",
        "site v49 (initial)",
    ]

    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)
    assert calc.status == "created"
    assert calc.cause == "initial"
    stored = calcs(factory)[0]
    assert stored.valid_hours == 72
    assert stored.delta_p50 is None
    assert stored.p90 < stored.p50
    assert stored.master_versions["turbine"]["version"] == 49


def test_rerun_is_idempotent(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    revisions = count(factory, MeasurementRevision)

    second = run_ingest(factory, source)
    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)

    assert second.sync_mode == "incremental"
    assert (second.rows_new, second.rows_revised) == (0, 0)
    assert second.rows_unchanged == second.rows_seen
    assert second.master_changes == []
    assert count(factory, MeasurementRevision) == revisions
    assert count(factory, MasterDataSnapshot) == 3
    assert calc.status == "unchanged"
    assert len(calcs(factory)) == 1


def test_watermark_drives_incremental_sync(factory: Factory, source: FakeSource) -> None:
    run_ingest(factory, source)
    watermark = runs(factory)[0].watermark_after
    assert watermark is not None

    run_ingest(factory, source)

    assert source.calls[-1]["updated_since"] == watermark - WATERMARK_OVERLAP
    # Only the newest row (updated 10 min before the watermark or later) is re-delivered.
    assert runs(factory)[1].rows_seen == 1
    assert runs(factory)[1].watermark_after == watermark


def test_empty_backfill_keeps_full_mode(factory: Factory) -> None:
    source = FakeSource(measurements=[])
    run_ingest(factory, source)
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).status == "skipped"

    second = run_ingest(factory, source)
    assert second.sync_mode == "full"


def test_revised_value_appends_revision_and_new_snapshot(
    factory: Factory, source: FakeSource
) -> None:
    cycle(factory, source)
    before = calcs(factory)[0]
    old_speed = source.measurements[10]["wind_speed"]
    late = START + timedelta(days=10)
    source.measurements[10] = row(10, old_speed + 3.0, version=2, updated_at=late)

    outcome = run_ingest(factory, source)
    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)

    assert (outcome.rows_new, outcome.rows_revised) == (0, 1)
    assert count(factory, MeasurementRevision) == 73
    with factory() as s:
        current = s.get(Measurement, ("MM-1", START + timedelta(hours=10)))
        assert current is not None
        assert current.version == 2
        assert current.wind_speed_ms == pytest.approx(old_speed + 3.0)
        history = s.scalars(
            select(MeasurementRevision.version).where(
                MeasurementRevision.ts_utc == START + timedelta(hours=10)
            )
        ).all()
        assert sorted(history) == [1, 2]
    assert calc.status == "created"
    assert calc.cause == "revised_measurements"
    after = calcs(factory)[1]
    assert after.previous_id == before.id
    assert after.delta_p50 == pytest.approx(after.p50 - before.p50)
    assert after.delta_p90 == pytest.approx(after.p90 - before.p90)
    assert after.delta_p50 is not None
    assert after.delta_p50 > 0  # higher wind speed, more energy
    assert after.cause_details["revised_hours"] == 1


def test_older_version_does_not_replace_current(factory: Factory, source: FakeSource) -> None:
    source.measurements[5] = row(5, 9.0, version=3)
    cycle(factory, source)
    source.measurements.append(row(5, 1.0, version=2, updated_at=START + timedelta(days=20)))

    outcome = run_ingest(factory, source)

    assert (outcome.rows_new, outcome.rows_revised) == (0, 0)
    assert count(factory, MeasurementRevision) == 73  # kept as history
    with factory() as s:
        current = s.get(Measurement, ("MM-1", START + timedelta(hours=5)))
        assert current is not None
        assert current.version == 3
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).status == "unchanged"


def test_touch_without_content_change_is_not_a_revision(
    factory: Factory, source: FakeSource
) -> None:
    cycle(factory, source)
    source.measurements[3] = {
        **source.measurements[3],
        "updated_at": iso(START + timedelta(days=9)),
    }

    outcome = run_ingest(factory, source)

    assert outcome.rows_revised == 0
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).status == "unchanged"


def test_new_and_revised_measurements_combine_causes(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    later = START + timedelta(days=10)
    source.measurements[0] = row(0, 11.0, version=2, updated_at=later)
    source.measurements += [row(h, 7.0, updated_at=later) for h in range(72, 75)]

    run_ingest(factory, source)
    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)

    assert calc.cause == "new_measurements, revised_measurements"
    details = calcs(factory)[-1].cause_details
    assert details["new_hours"] == 3
    assert details["revised_hours"] == 1


def test_master_data_change_creates_snapshot(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    source.turbine = turbine_payload(version=50, rated_kw=3400)

    outcome = run_ingest(factory, source)
    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)

    assert outcome.master_changes == ["turbine v49→v50"]
    with factory() as s:
        versions = s.scalars(
            select(MasterDataSnapshot.version)
            .where(MasterDataSnapshot.entity == "turbine")
            .order_by(MasterDataSnapshot.id)
        ).all()
    assert versions == [49, 50]
    assert calc.cause == "master_data_changed: turbine v49→v50"
    first, second = calcs(factory)
    assert second.master_versions["turbine"]["version"] == 50
    assert second.delta_p50 == pytest.approx(second.p50 - first.p50)
    assert second.delta_p50 is not None
    assert second.delta_p50 < 0


def test_unversioned_mast_change_bumps_local_version(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    source.mast = {**source.mast, "name": "Renamed mast"}

    outcome = run_ingest(factory, source)

    assert outcome.master_changes == ["mast v1→v2"]
    assert (
        run_calculation(factory, GapPolicy.EXTRAPOLATE).cause == "master_data_changed: mast v1→v2"
    )


def test_gap_policy_change_is_a_cause(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    calc = run_calculation(factory, GapPolicy.MEASURED_ONLY)
    assert calc.cause == "gap_policy_changed: extrapolate→measured_only"


def test_method_change_creates_snapshot_with_cause(
    factory: Factory, source: FakeSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Snapshot computed by the previous method version with the previous default policy.
    monkeypatch.setattr(calc_service, "CALC_VERSION", 1)
    cycle(factory, source)
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).status == "unchanged"
    monkeypatch.undo()

    outcome = run_calculation(factory, GapPolicy.FILL)

    assert outcome.status == "created"
    assert outcome.cause == "gap_policy_changed: extrapolate→fill, method_changed: v1→v2"
    first, second = calcs(factory)
    assert second.calc_version == calc_service.CALC_VERSION == 2
    assert second.gap_policy == "fill"
    assert second.previous_id == first.id
    assert second.cause_details["method_change"] == {"from_version": 1, "to_version": 2}
    assert second.cause_details["gap_policy_change"] == {"from": "extrapolate", "to": "fill"}
    assert second.delta_p50 == pytest.approx(second.p50 - first.p50)
    result = second.result
    assert result["gap_policy"] == "fill"
    assert result["headline"] == result["filled"]
    assert result["gross_filled_mwh"] == pytest.approx(result["filled"]["gross_mwh"])
    assert result["gap_fill"]["interpolated_hours"] >= 0
    assert {"measured_only", "extrapolated", "filled"} <= result.keys()
    # Same method and inputs again: no new snapshot.
    assert run_calculation(factory, GapPolicy.FILL).status == "unchanged"


def test_method_version_alone_changes_the_hash(
    factory: Factory, source: FakeSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calc_service, "CALC_VERSION", 1)
    run_ingest(factory, source)
    run_calculation(factory, GapPolicy.FILL)
    monkeypatch.undo()

    outcome = run_calculation(factory, GapPolicy.FILL)

    assert outcome.status == "created"
    assert outcome.cause == "method_changed: v1→v2"


def test_failure_mid_run_leaves_state_unchanged(factory: Factory, source: FakeSource) -> None:
    cycle(factory, source)
    watermark = runs(factory)[0].watermark_after
    later = START + timedelta(days=10)
    source.measurements += [row(h, 7.0, updated_at=later) for h in range(72, 140)]
    source.turbine = turbine_payload(version=50)
    source.fail_after_pages = 1

    with pytest.raises(SourceUnavailableError):
        run_ingest(factory, source)

    failed = runs(factory)[-1]
    assert failed.status == "failed"
    assert failed.error_message is not None
    assert "SourceUnavailableError" in failed.error_message
    assert failed.rows_seen == 25  # first page was processed, then rolled back
    assert failed.http_errors == 1
    assert failed.watermark_after == watermark
    assert count(factory, Measurement) == 72
    assert count(factory, MeasurementRevision) == 72
    assert count(factory, MasterDataSnapshot) == 3

    source.fail_after_pages = None
    recovered = run_ingest(factory, source)
    assert source.calls[-1]["updated_since"] == watermark - WATERMARK_OVERLAP  # type: ignore[operator]
    assert recovered.rows_new == 68
    assert recovered.master_changes == ["turbine v49→v50"]
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).cause == (
        "new_measurements, master_data_changed: turbine v49→v50"
    )


def test_duplicate_hour_with_different_offset(factory: Factory) -> None:
    source = FakeSource(
        measurements=[
            row(0, 8.0),
            row(1, 8.0, timestamp="2026-01-01T01:00:00Z"),
            row(1, 8.0, timestamp="2026-01-01T01:00:00+00:00"),
            row(1, 9.0, timestamp="2026-01-01T02:00:00+01:00"),
        ]
    )
    outcome = run_ingest(factory, source)

    assert outcome.rows_new == 2
    assert count(factory, Measurement) == 2
    assert count(factory, MeasurementRevision) == 4
    run_calculation(factory, GapPolicy.EXTRAPOLATE)
    assert calcs(factory)[0].result["duplicates_resolved"] == 2


def test_rejected_rows_mark_run_partial(factory: Factory, source: FakeSource) -> None:
    source.rejected_per_page = 1
    outcome = run_ingest(factory, source)
    assert outcome.status == "partial"
    assert outcome.rows_rejected == 3
    assert runs(factory)[0].rows_rejected == 3


def test_orphaned_running_runs_are_failed(factory: Factory) -> None:
    with factory() as s, s.begin():
        s.add(IngestRun(started_at=datetime.now(UTC), status="running", trigger="worker"))
    assert fail_orphaned_runs(factory) == 1
    assert runs(factory)[0].status == "failed"


# --- master data rollbacks ------------------------------------------------------


def test_master_data_rollback_reuses_snapshot_and_is_a_cause(
    factory: Factory, source: FakeSource
) -> None:
    cycle(factory, source)
    source.turbine = turbine_payload(version=50, rated_kw=3400)
    cycle(factory, source)
    source.turbine = turbine_payload(version=49)  # upstream serves the earlier payload again

    outcome = run_ingest(factory, source)
    calc = run_calculation(factory, GapPolicy.EXTRAPOLATE)

    assert outcome.status == "ok"
    assert outcome.master_changes == ["turbine v50→v49"]
    with factory() as s:
        turbines = s.scalars(
            select(MasterDataSnapshot)
            .where(MasterDataSnapshot.entity == "turbine")
            .order_by(MasterDataSnapshot.id)
        ).all()
    assert [t.version for t in turbines] == [49, 50]  # no duplicate row
    assert calc.cause == "master_data_changed: turbine v50→v49"
    first, _second, third = calcs(factory)
    assert third.master_versions["turbine"]["snapshot_id"] == turbines[0].id
    assert third.p50 == pytest.approx(first.p50)

    again = run_ingest(factory, source)  # stable again: no change, no new calculation
    assert again.master_changes == []
    assert run_calculation(factory, GapPolicy.EXTRAPOLATE).status == "unchanged"


def test_master_data_rollback_logs_warning(factory: Factory, source: FakeSource) -> None:
    run_ingest(factory, source)
    source.turbine = turbine_payload(version=50)
    run_ingest(factory, source)
    source.turbine = turbine_payload(version=49)
    with capture_logs() as events:
        run_ingest(factory, source)
    regressions = [e for e in events if e["event"] == "master_data_version_regressed"]
    assert len(regressions) == 1
    assert regressions[0]["log_level"] == "warning"
    assert (regressions[0]["entity"], regressions[0]["from_version"]) == ("turbine", 50)
    assert regressions[0]["to_version"] == 49


def test_unversioned_mast_revert_reuses_local_version(factory: Factory, source: FakeSource) -> None:
    run_ingest(factory, source)
    original = dict(source.mast)
    source.mast = {**original, "name": "Renamed mast"}
    run_ingest(factory, source)
    source.mast = original

    outcome = run_ingest(factory, source)

    assert outcome.master_changes == ["mast v2→v1"]
    with factory() as s:
        assert s.scalar(select(func.count()).where(MasterDataSnapshot.entity == "mast")) == 2


# --- reconciliation ---------------------------------------------------------------


class MovingClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now


def test_reconciliation_heals_row_skipped_by_offset_drift(factory: Factory) -> None:
    source = FakeSource(measurements=rows(60))

    def oldest_rolls_off(number: int, src: FakeSource) -> None:
        if number == 1 and src.measurements[0]["timestamp"] == iso(START):
            del src.measurements[0]  # the offset of page 2 now skips hour 25

    source.after_page = oldest_rolls_off
    clock = MovingClock(datetime(2026, 3, 1, tzinfo=UTC))

    first = run_ingest(factory, source, clock=clock)
    hour_25 = ("MM-1", START + timedelta(hours=25))
    with factory() as s:
        assert s.get(Measurement, hour_25) is None
    assert (first.sync_mode, first.trigger) == ("full", "initial")
    assert first.rows_seen == 59

    clock.now += timedelta(hours=1)
    incremental = run_ingest(factory, source, clock=clock)
    assert incremental.sync_mode == "incremental"
    with factory() as s:
        assert s.get(Measurement, hour_25) is None  # incremental syncs cannot see it

    clock.now += timedelta(hours=24)
    reconcile = run_ingest(factory, source, clock=clock)

    assert (reconcile.sync_mode, reconcile.trigger) == ("full", "reconcile")
    assert reconcile.rows_new == 1
    with factory() as s:
        assert s.get(Measurement, hour_25) is not None
    assert [r.trigger for r in runs(factory)] == ["initial", "worker", "reconcile"]
    assert source.calls[-1] == {"since": None, "updated_since": None}

    clock.now += timedelta(hours=1)
    assert run_ingest(factory, source, clock=clock).sync_mode == "incremental"


def test_reconciliation_interval_is_configurable(factory: Factory, source: FakeSource) -> None:
    clock = MovingClock(datetime(2026, 3, 1, tzinfo=UTC))
    run_ingest(factory, source, clock=clock)
    clock.now += timedelta(hours=2)
    hourly = run_ingest(factory, source, clock=clock, full_resync_interval=timedelta(hours=1))
    assert hourly.sync_mode == "full"
    clock.now += timedelta(minutes=5)
    assert run_ingest(factory, source, clock=clock, force_full=True).trigger == "reconcile"
    assert run_ingest(factory, source, clock=clock, full_resync_interval=None).sync_mode == (
        "incremental"
    )


def test_incremental_page_drift_is_healed_by_reconciliation(factory: Factory) -> None:
    """A revised row moving between pages of an incremental sync is skipped, then healed."""
    source = FakeSource(measurements=rows(10), page_size=2)
    clock = MovingClock(datetime(2026, 3, 1, tzinfo=UTC))
    run_ingest(factory, source, clock=clock)
    later = START + timedelta(days=30)
    for h in range(4):
        source.measurements[h] = row(h, 11.0, version=2, updated_at=later + timedelta(minutes=h))

    def first_revision_touched_again(number: int, src: FakeSource) -> None:
        if number == 1:  # hour 0 is revised again and jumps to the end of updated_at order
            src.measurements[0] = row(0, 12.0, version=3, updated_at=later + timedelta(hours=1))
            src.measurements[2] = row(2, 13.0, version=3, updated_at=later + timedelta(hours=2))

    def versions() -> list[int]:
        with factory() as s:
            current = {m.ts_utc: m.version for m in s.scalars(select(Measurement))}
        return [current[START + timedelta(hours=h)] for h in range(4)]

    source.after_page = first_revision_touched_again
    clock.now += timedelta(hours=1)
    run_ingest(factory, source, clock=clock)
    source.after_page = None
    assert versions() == [3, 1, 3, 2]  # hour 1's revision slid past the offset cursor
    clock.now += timedelta(hours=1)
    assert run_ingest(factory, source, clock=clock).sync_mode == "incremental"
    assert versions() == [3, 1, 3, 2]  # behind the watermark: incremental never sees it

    clock.now += timedelta(days=1)
    assert run_ingest(factory, source, clock=clock).trigger == "reconcile"
    assert versions() == [3, 2, 3, 2]


# --- concurrency ------------------------------------------------------------------


def _values(hour: int, speed: float, version: int, updated: datetime) -> dict[str, Any]:
    raw = RawMeasurement.model_validate(row(hour, speed, version=version, updated_at=updated))
    now = START + timedelta(days=365)
    candidate = _candidate_from_source(raw, "MM-1", f"hash-{hour}-{version}-{speed}", now)
    return candidate.values


def test_upsert_never_replaces_higher_precedence_row(factory: Factory) -> None:
    run_ingest(factory, FakeSource(measurements=[]))  # provides an ingest_run row
    hour = ("MM-1", START + timedelta(hours=1))
    t = START + timedelta(days=1)

    def upsert(speed: float, version: int, updated: datetime) -> bool:
        with factory() as s, s.begin():
            return _upsert_current(
                s, _values(1, speed, version, updated), run_id=1, now=t, changed=True
            )

    def stored() -> tuple[int, float | None]:
        with factory() as s:
            m = s.get(Measurement, hour)
            assert m is not None
            return m.version, m.wind_speed_ms

    assert upsert(8.0, 3, t)
    assert not upsert(5.0, 2, t + timedelta(days=1))  # stale writer, lower version
    assert stored() == (3, 8.0)
    assert not upsert(6.0, 3, t - timedelta(hours=1))  # same version, older updated_at
    assert stored() == (3, 8.0)
    assert upsert(7.0, 3, t + timedelta(hours=1))  # same version, newer
    assert stored() == (3, 7.0)
    assert upsert(9.0, 4, t - timedelta(days=5))  # higher version always wins
    assert stored() == (4, 9.0)


def test_orphans_are_only_failed_while_holding_the_lock(factory: Factory, engine: Engine) -> None:
    with factory() as s, s.begin():
        s.add(IngestRun(started_at=datetime.now(UTC), status="running", trigger="worker"))

    with engine.connect() as other_worker:
        other_worker.execute(text("SELECT pg_advisory_lock(:k)"), {"k": WORKER_LOCK_KEY})
        assert fail_orphaned_runs(factory) == 0
        assert runs(factory)[0].status == "running"  # the other worker's live run
        other_worker.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": WORKER_LOCK_KEY})

    assert fail_orphaned_runs(factory) == 1
    assert runs(factory)[0].status == "failed"


def test_worker_lock_is_exclusive(factory: Factory) -> None:
    with worker_lock(factory) as first:
        assert first
        with worker_lock(factory) as second:
            assert not second
    with worker_lock(factory) as again:
        assert again
