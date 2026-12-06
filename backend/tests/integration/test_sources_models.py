"""Raw source models parse the messy payloads the real API delivers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from windiq.sources import MeasurementPage, RawMeasurement
from windiq.sources.base import parse_iso_timestamp


def make(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "timestamp": "2026-07-20T10:00:00+02:00",
        "wind_speed": 6.42,
        "unit": "m/s",
        "wind_direction_deg": 238,
        "version": 1,
        "updated_at": "2026-07-20T08:04:12Z",
    }
    return {**base, **overrides}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (6.42, 6.42),
        (7, 7.0),
        ("2.55", "2.55"),
        ("2,55", "2,55"),
        (None, None),
        (-999, -999.0),
        ("n/a", "n/a"),
    ],
)
def test_mixed_wind_speed_types(raw: object, expected: object) -> None:
    m = RawMeasurement.model_validate(make(wind_speed=raw))
    assert m.wind_speed == expected
    assert type(m.wind_speed) is type(expected)


def test_timestamps_kept_raw_and_parsed_with_offset() -> None:
    m = RawMeasurement.model_validate(make())
    assert m.timestamp == "2026-07-20T10:00:00+02:00"
    assert m.timestamp_parsed == datetime(2026, 7, 20, 10, tzinfo=timezone(timedelta(hours=2)))
    assert m.timestamp_parsed is not None
    assert m.timestamp_parsed.astimezone(UTC) == datetime(2026, 7, 20, 8, tzinfo=UTC)
    assert m.updated_at_parsed == datetime(2026, 7, 20, 8, 4, 12, tzinfo=UTC)


@pytest.mark.parametrize("ts", ["2026-07-20T08:00:00Z", "2026-07-20T08:00:00+00:00"])
def test_z_and_utc_offset_equivalent(ts: str) -> None:
    m = RawMeasurement.model_validate(make(timestamp=ts))
    assert m.timestamp_parsed == datetime(2026, 7, 20, 8, tzinfo=UTC)


def test_unknown_fields_ignored_but_kept_in_payload() -> None:
    m = RawMeasurement.model_validate(make(quality="A", unit="km/h"))
    assert not hasattr(m, "quality")
    assert m.source_payload["quality"] == "A"
    assert m.unit == "km/h"
    assert "source_payload" not in m.model_dump()


def test_unparseable_updated_at_is_tolerated() -> None:
    m = RawMeasurement.model_validate(make(updated_at="yesterday"))
    assert m.updated_at == "yesterday"
    assert m.updated_at_parsed is None


@pytest.mark.parametrize("ts", ["2026-07-20T08:00:00", "garbage", ""])
def test_timestamp_without_offset_is_invalid(ts: str) -> None:
    with pytest.raises(ValidationError, match="UTC offset"):
        RawMeasurement.model_validate(make(timestamp=ts))


def test_parse_iso_timestamp() -> None:
    assert parse_iso_timestamp(" 2026-01-01T00:00:00Z ") == datetime(2026, 1, 1, tzinfo=UTC)
    assert parse_iso_timestamp("2026-01-01") is None


def test_page_from_payload_keeps_good_rows() -> None:
    result = MeasurementPage.from_payload(
        {"data": [make(), make(version="x"), make(wind_speed="12,3")], "next_cursor": ""}
    )
    assert [m.wind_speed for m in result.data] == [6.42, "12,3"]
    assert len(result.rejected) == 1
    assert result.rejected[0].reason.startswith("version")
    assert result.next_cursor is None


@pytest.mark.parametrize("value", ["0001-01-01T00:00+01:00", "9999-12-31T23:00-02:00"])
def test_timestamps_outside_the_utc_range_are_invalid(value: str) -> None:
    """They parse, but cannot be converted to UTC (OverflowError) and must not crash."""
    assert parse_iso_timestamp(value) is None
    with pytest.raises(ValidationError, match="timestamp is not ISO 8601"):
        RawMeasurement.model_validate(make(timestamp=value))
    assert RawMeasurement.model_validate(make(updated_at=value)).updated_at_parsed is None
