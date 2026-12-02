"""Ingest and calculation against a real PostgreSQL database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.fakes import START, FakeSource, iso, row, rows, turbine_payload
from windiq.calc import run_calculation
from windiq.core import GapPolicy
from windiq.db.models import (
    Calculation,
    IngestRun,
    MasterDataSnapshot,
    Measurement,
    MeasurementRevision,
)
from windiq.ingest import WATERMARK_OVERLAP, fail_orphaned_runs, run_ingest
from windiq.sources import SourceUnavailableError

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
