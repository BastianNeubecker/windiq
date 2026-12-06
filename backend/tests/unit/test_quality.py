from datetime import UTC, datetime

import pytest

from windiq.core.models import QualityFlag, RawWindSpeed
from windiq.core.quality import (
    MAX_PLAUSIBLE_MS,
    SENTINEL_THRESHOLD,
    assess,
    clean,
    parse_number,
    parse_utc,
)

from .conftest import raw

F = QualityFlag


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (7.23, (7.23, False)),
        (7, (7.0, False)),
        ("7.23", (7.23, True)),
        ("7,23", (7.23, True)),
        (" 6.5 ", (6.5, True)),
        ("-0.4", (-0.4, True)),
        ("1e1", (10.0, True)),
        (",5", (0.5, True)),
        ("abc", (None, True)),
        ("", (None, True)),
        ("nan", (None, True)),
        ("inf", (None, True)),
        ("1.234,5", (None, True)),
        ("1_000", (None, True)),
        (float("nan"), (None, False)),
        (float("inf"), (None, False)),
        (10**400, (None, False)),
        (True, (None, False)),
        (None, (None, False)),
    ],
)
def test_parse_number(value: RawWindSpeed, expected: tuple[float | None, bool]) -> None:
    assert parse_number(value) == expected


@pytest.mark.parametrize(
    ("value", "unit", "speed", "flag"),
    [
        (5.0, "m/s", 5.0, F.OK),
        (0.0, "m/s", 0.0, F.OK),
        (18.0, "km/h", 5.0, F.CONVERTED_UNIT),
        ("18", "km/h", 5.0, F.CONVERTED_UNIT),  # unit conversion outranks parsed_string
        ("5,5", "m/s", 5.5, F.PARSED_STRING),
        ("5.5", "m/s", 5.5, F.PARSED_STRING),
        (None, "m/s", None, F.MISSING),
        (None, "kn", None, F.MISSING),
        ("n/a", "m/s", None, F.UNPARSEABLE),
        (-999, "m/s", None, F.SENTINEL),
        (-999.0, "km/h", None, F.SENTINEL),  # sentinel judged on the raw value
        ("-999", "m/s", None, F.SENTINEL),
        (SENTINEL_THRESHOLD, "m/s", None, F.SENTINEL),
        (-899.9, "m/s", None, F.NEGATIVE),
        (-0.3, "m/s", None, F.NEGATIVE),
        (-1.0, "km/h", None, F.NEGATIVE),
        (MAX_PLAUSIBLE_MS, "m/s", 40.0, F.OK),
        (40.01, "m/s", None, F.IMPLAUSIBLE),
        (83.0, "m/s", None, F.IMPLAUSIBLE),
        (144.0, "km/h", 40.0, F.CONVERTED_UNIT),
        (145.0, "km/h", None, F.IMPLAUSIBLE),
        (5.0, "knots", None, F.UNKNOWN_UNIT),
        (5.0, "", None, F.UNKNOWN_UNIT),
    ],
)
def test_assess(value: RawWindSpeed, unit: str, speed: float | None, flag: QualityFlag) -> None:
    got_speed, got_flag = assess(value, unit)
    assert got_flag is flag
    if speed is None:
        assert got_speed is None
    else:
        assert got_speed == pytest.approx(speed)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-07-20T14:00:00Z", datetime(2026, 7, 20, 14, tzinfo=UTC)),
        ("2026-07-20T14:00:00+00:00", datetime(2026, 7, 20, 14, tzinfo=UTC)),
        ("2026-07-20T16:00:00+02:00", datetime(2026, 7, 20, 14, tzinfo=UTC)),
        ("2026-01-01T01:00:00+02:00", datetime(2025, 12, 31, 23, tzinfo=UTC)),
        ("2026-07-20T14:00:00", None),  # naive
        ("not a date", None),
        ("0001-01-01T00:00+01:00", None),  # before datetime.min in UTC (OverflowError)
        ("9999-12-31T23:00-02:00", None),  # after datetime.max in UTC
    ],
)
def test_parse_utc(text: str, expected: datetime | None) -> None:
    assert parse_utc(text) == expected


def test_clean_normalises_and_floors_to_hour() -> None:
    result = clean([raw(timestamp="2026-07-20T16:30:00+02:00")])
    assert result.hours[0].hour_utc == datetime(2026, 7, 20, 14, tzinfo=UTC)


def test_clean_sorts_hours_and_keeps_raw_values() -> None:
    result = clean(
        [
            raw(timestamp="2026-01-01T02:00:00Z", wind_speed="4,2"),
            raw(timestamp="2026-01-01T01:00:00Z", wind_speed=None),
        ]
    )
    assert [h.hour_utc.hour for h in result.hours] == [1, 2]
    assert result.hours[0].flag is F.MISSING
    assert result.hours[0].wind_speed_ms is None
    assert result.hours[1].raw_wind_speed == "4,2"
    assert result.hours[1].wind_speed_ms == pytest.approx(4.2)


def test_clean_rejects_bad_timestamps() -> None:
    result = clean([raw(timestamp="2026-01-01T00:00:00"), raw(timestamp="garbage"), raw()])
    assert result.rejected_rows == 2
    assert len(result.hours) == 1


def test_duplicate_same_utc_hour_different_offsets_highest_version_wins() -> None:
    rows = [
        raw(timestamp="2026-07-20T14:00:00Z", wind_speed=9.0, version=3,
            updated_at="2026-07-20T14:05:00Z"),
        raw(timestamp="2026-07-20T16:00:00+02:00", wind_speed=4.0, version=2,
            updated_at="2026-07-25T00:00:00Z"),
    ]  # fmt: skip
    for ordering in (rows, rows[::-1]):
        result = clean(ordering)
        assert len(result.hours) == 1
        assert result.hours[0].wind_speed_ms == 9.0
        assert result.hours[0].version == 3
        assert result.duplicates_resolved == 1


def test_duplicate_same_version_newest_updated_at_wins() -> None:
    rows = [
        raw(timestamp="2026-07-20T14:00:00Z", wind_speed=9.0, version=2,
            updated_at="2026-07-21T10:00:00+02:00"),  # 08:00Z
        raw(timestamp="2026-07-20T16:00:00+02:00", wind_speed=4.0, version=2,
            updated_at="2026-07-21T09:00:00Z"),
    ]  # fmt: skip
    for ordering in (rows, rows[::-1]):
        assert clean(ordering).hours[0].wind_speed_ms == 4.0


def test_duplicate_unparseable_updated_at_loses() -> None:
    rows = [
        raw(wind_speed=9.0, updated_at="garbage"),
        raw(wind_speed=4.0, updated_at="2020-01-01T00:00:00Z"),
    ]
    for ordering in (rows, rows[::-1]):
        assert clean(ordering).hours[0].wind_speed_ms == 4.0


def test_identical_redelivery_counts_as_duplicate() -> None:
    result = clean(
        [raw(timestamp="2026-01-01T00:00:00Z"), raw(timestamp="2026-01-01T00:00:00+00:00")]
    )
    assert len(result.hours) == 1
    assert result.duplicates_resolved == 1


def test_empty_input() -> None:
    result = clean([])
    assert result.hours == ()
    assert result.duplicates_resolved == 0
