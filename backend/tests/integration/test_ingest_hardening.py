"""Bad upstream data must never stop ingestion or leak database internals."""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from structlog.testing import capture_logs

from tests.integration.fakes import START, FakeSource, row, rows, site_payload, turbine_payload
from windiq.db.models import IngestRun, MasterDataSnapshot, Measurement
from windiq.ingest import run_ingest
from windiq.ingest.service import public_error_message
from windiq.sources import MeasurementPage, RawMeasurement, SourceProtocolError

pytestmark = pytest.mark.db

Factory = sessionmaker[Session]
NOW = START + timedelta(days=4)


def at(moment: datetime) -> Any:
    return lambda: moment


def runs(factory: Factory) -> list[IngestRun]:
    with factory() as s:
        return list(s.scalars(select(IngestRun).order_by(IngestRun.id)))


def measurement_count(factory: Factory) -> int:
    with factory() as s:
        return int(s.scalar(select(func.count()).select_from(Measurement)) or 0)


BAD_ROWS = {
    "version_overflow": {**row(80), "version": 2**31},
    "direction_overflow": {**row(81), "wind_direction_deg": 2**31},
    "unit_too_long": {**row(82), "unit": "m" * 33},
    # Valid ISO 8601 (fromisoformat accepts any number of fraction digits), but > 64 chars.
    "timestamp_too_long": {**row(83), "timestamp": "2026-01-04T11:00:00." + "0" * 60 + "Z"},
    "updated_at_too_long": {**row(84), "updated_at": "2026-01-04T12:05:00." + "0" * 60 + "Z"},
    "timestamp_underflow": {**row(85), "timestamp": "0001-01-01T00:00+01:00"},
    "timestamp_overflow": {**row(86), "timestamp": "9999-12-31T23:00-02:00"},
}


@pytest.mark.parametrize("bad", BAD_ROWS.values(), ids=BAD_ROWS.keys())
def test_bad_row_is_rejected_alone(factory: Factory, bad: dict[str, Any]) -> None:
    """Values the columns cannot hold are rejected per row; the sync still commits."""
    source = FakeSource(measurements=[*rows(72), bad])
    outcome = run_ingest(factory, source, clock=at(NOW))
    assert outcome.status == "partial"
    assert outcome.rows_rejected == 1
    assert outcome.rows_new == 72
    assert measurement_count(factory) == 72


def test_bad_rows_are_rejected_with_a_reason() -> None:
    page = MeasurementPage.from_payload({"data": [row(0), *BAD_ROWS.values()]})
    assert len(page.data) == 1
    reasons = [r.reason for r in page.rejected]
    assert len(reasons) == len(BAD_ROWS)
    assert "version: Input should be less than or equal to 2147483647" in reasons[0]
    assert "unit: String should have at most 32 characters" in reasons[2]
    assert "timestamp: String should have at most 64 characters" in reasons[3]
    assert "timestamp is not ISO 8601 with a UTC offset" in reasons[5]


def test_master_data_with_nan_keeps_previous_version(factory: Factory) -> None:
    source = FakeSource(measurements=rows(72))
    run_ingest(factory, source, clock=at(NOW))

    source.turbine = {**turbine_payload(version=50), "rated_power_kw": math.nan}
    source.site = {**site_payload(version=50), "ignored_extra": math.inf}  # JSONB rejects it
    source.measurements += [row(72), row(73)]
    with capture_logs() as events:
        outcome = run_ingest(factory, source, clock=at(NOW + timedelta(minutes=5)))

    assert outcome.status == "partial"
    assert outcome.master_changes == []
    assert outcome.rows_new == 2  # measurements are still ingested
    run = runs(factory)[-1]
    assert run.status == "partial"
    assert run.error_message is not None
    assert run.error_message.startswith("master data rejected, previous version kept: turbine: ")
    assert "site: " in run.error_message
    rejected = [e for e in events if e["event"] == "master_data_rejected"]
    assert [e["entity"] for e in rejected] == ["turbine", "site"]
    assert all(e["kept_version"] == 49 for e in rejected)
    with factory() as s:
        versions = s.scalars(select(MasterDataSnapshot.version)).all()
    assert sorted(versions) == [1, 49, 49]

    # A valid payload is picked up again on the next sync.
    source.turbine = turbine_payload(version=50)
    source.site = site_payload(version=49)
    healed = run_ingest(factory, source, clock=at(NOW + timedelta(minutes=10)))
    assert healed.status == "ok"
    assert healed.master_changes == ["turbine v49→v50"]
    assert runs(factory)[-1].error_message is None


def test_master_data_version_overflow_keeps_previous_version(factory: Factory) -> None:
    source = FakeSource(measurements=rows(72))
    run_ingest(factory, source, clock=at(NOW))
    source.site = {**site_payload(), "version": 2**31}
    outcome = run_ingest(factory, source, clock=at(NOW + timedelta(minutes=5)))
    assert outcome.status == "partial"
    assert outcome.error is not None
    assert "site" in outcome.error


def test_invalid_master_data_on_first_sync_fails(factory: Factory) -> None:
    source = FakeSource(measurements=rows(72))
    source.turbine = {**turbine_payload(), "hub_height_m": math.nan}
    with pytest.raises(SourceProtocolError):
        run_ingest(factory, source, clock=at(NOW))
    assert runs(factory)[-1].status == "failed"
    assert measurement_count(factory) == 0


def test_future_updated_at_does_not_move_the_watermark(factory: Factory) -> None:
    source = FakeSource(measurements=rows(72))
    first = run_ingest(factory, source, clock=at(NOW))
    poisoned = row(72, updated_at=datetime(9999, 1, 1, tzinfo=UTC))
    source.measurements.append(poisoned)

    with capture_logs() as events:
        outcome = run_ingest(factory, source, clock=at(NOW + timedelta(minutes=5)))

    assert outcome.rows_new == 1  # the row itself is kept
    assert outcome.watermark_after == first.watermark_after
    assert any(
        e["event"] == "future_updated_at_ignored_for_watermark" and e["count"] == 1 for e in events
    )


def test_poisoned_stored_watermark_is_clamped(factory: Factory) -> None:
    source = FakeSource(measurements=rows(72))
    run_ingest(factory, source, clock=at(NOW))
    with factory() as s, s.begin():
        last = s.scalars(select(IngestRun).order_by(IngestRun.id.desc())).first()
        assert last is not None
        last.watermark_after = datetime(9999, 1, 1, tzinfo=UTC)

    later = NOW + timedelta(minutes=5)
    outcome = run_ingest(factory, source, clock=at(later), full_resync_interval=None)

    assert outcome.sync_mode == "full"
    assert outcome.watermark_before == later
    assert outcome.watermark_after == later
    assert source.calls[-1]["updated_since"] is None


class _UncheckedSource(FakeSource):
    """Bypasses validation, so a value the database rejects reaches the INSERT."""

    def iter_measurement_pages(
        self, *, since: datetime | None = None, updated_since: datetime | None = None
    ) -> Iterator[MeasurementPage]:
        good = RawMeasurement.model_validate(row(0))
        bad = good.model_copy(update={"version": 2**40})
        yield MeasurementPage(data=[good, bad], next_cursor=None)


def test_database_error_is_stored_without_sql_or_parameters(factory: Factory) -> None:
    with capture_logs() as events, pytest.raises(Exception, match="out of range"):
        run_ingest(factory, _UncheckedSource(), clock=at(NOW))

    message = runs(factory)[-1].error_message
    assert message is not None
    assert message.startswith("DataError: NumericValueOutOfRange: ")
    assert "INSERT" not in message
    assert "[SQL" not in message
    assert "1099511627776" not in message  # the bound parameter
    detail = next(e for e in events if e["event"] == "ingest_database_error")["detail"]
    assert "INSERT" in detail  # full statement only in the logs


def test_public_error_message_keeps_other_errors() -> None:
    assert public_error_message(ValueError("boom")) == "ValueError: boom"
