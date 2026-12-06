"""Parsing, quality flagging, UTC normalisation and duplicate resolution."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from windiq.core.models import (
    CleanHour,
    CleaningResult,
    QualityFlag,
    RawMeasurement,
    RawWindSpeed,
)
from windiq.core.units import SpeedUnit, parse_unit, to_ms

SENTINEL_THRESHOLD = -900.0
"""Raw values at or below this (before unit conversion) are logger error codes such as -999."""

MAX_PLAUSIBLE_MS = 40.0
"""Hourly means above this (after conversion) are physically implausible."""

MAX_FUTURE_SKEW = timedelta(hours=2)
"""Rows timestamped further than this after "now" are dropped (flag ``future_timestamp``)
so that a single stray value cannot move the calculation window into the future."""

_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")
_MIN_UTC = datetime.min.replace(tzinfo=UTC)


def parse_number(raw: RawWindSpeed) -> tuple[float | None, bool]:
    """Parse a raw wind speed into a finite float.

    Returns ``(value, from_string)``; ``value`` is None when unparseable. Strings accept
    ``.`` or ``,`` as decimal separator; NaN, infinity, booleans and thousands separators
    are rejected.
    """
    if raw is None or isinstance(raw, bool):
        return None, False
    if isinstance(raw, str):
        text = raw.strip()
        if not _NUMBER_RE.fullmatch(text):
            return None, True
        return float(text.replace(",", ".")), True
    try:
        value = float(raw)
    except OverflowError:
        return None, False
    return (value if math.isfinite(value) else None), False


def assess(raw: RawWindSpeed, unit: str | None) -> tuple[float | None, QualityFlag]:
    """Classify one raw value and return ``(speed_ms, flag)``; speed is None when invalid.

    Checks run in this order, the first match wins: missing, unparseable, sentinel,
    unknown_unit, negative, implausible. Valid values get converted_unit (km/h input),
    else parsed_string (string input), else ok.
    """
    if raw is None:
        return None, QualityFlag.MISSING
    value, from_string = parse_number(raw)
    if value is None:
        return None, QualityFlag.UNPARSEABLE
    if value <= SENTINEL_THRESHOLD:
        return None, QualityFlag.SENTINEL
    speed_unit = parse_unit(unit)
    if speed_unit is None:
        return None, QualityFlag.UNKNOWN_UNIT
    speed = to_ms(value, speed_unit)
    if speed < 0:
        return None, QualityFlag.NEGATIVE
    if speed > MAX_PLAUSIBLE_MS:
        return None, QualityFlag.IMPLAUSIBLE
    if speed_unit is SpeedUnit.KILOMETERS_PER_HOUR:
        return speed, QualityFlag.CONVERTED_UNIT
    if from_string:
        return speed, QualityFlag.PARSED_STRING
    return speed, QualityFlag.OK


def parse_utc(text: str) -> datetime | None:
    """Parse an ISO 8601 timestamp with offset into an aware UTC datetime; None if invalid.

    Naive timestamps are rejected: their hour cannot be placed reliably.
    """
    try:
        parsed = datetime.fromisoformat(text.strip())
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(UTC)
    except (ValueError, AttributeError, OverflowError):  # overflow: e.g. 0001-01-01T00:00+01:00
        return None


def hour_start(moment: datetime) -> datetime:
    """Truncate an aware datetime to the start of its hour."""
    return moment.replace(minute=0, second=0, microsecond=0)


def precedence_key(row: RawMeasurement) -> tuple[int, datetime, str, str, str, str, int]:
    """Sort key: highest version, then newest updated_at; the rest only makes ties
    deterministic so the winner does not depend on input order."""
    updated = parse_utc(row.updated_at) if isinstance(row.updated_at, str) else None
    direction = row.wind_direction_deg if row.wind_direction_deg is not None else -1
    return (
        row.version,
        updated or _MIN_UTC,
        row.timestamp,
        type(row.wind_speed).__name__,
        repr(row.wind_speed),
        row.unit,
        direction,
    )


def is_future(moment: datetime, now: datetime) -> bool:
    """True if ``moment`` lies more than ``MAX_FUTURE_SKEW`` after ``now``."""
    return moment > now + MAX_FUTURE_SKEW


def clean(measurements: Iterable[RawMeasurement], *, now: datetime | None = None) -> CleaningResult:
    """Normalise rows to UTC hours, keep one current row per hour and flag it.

    Rows with an unparseable or naive timestamp are dropped and counted as rejected.
    With ``now`` given, rows more than ``MAX_FUTURE_SKEW`` in the future are dropped
    and counted as ``future_rows``.
    """
    winners: dict[datetime, tuple[tuple[int, datetime, str, str, str, str, int], RawMeasurement]]
    winners = {}
    rejected = 0
    duplicates = 0
    future = 0
    for row in measurements:
        moment = parse_utc(row.timestamp) if isinstance(row.timestamp, str) else None
        if moment is None:
            rejected += 1
            continue
        if now is not None and is_future(moment, now):
            future += 1
            continue
        hour = hour_start(moment)
        key = precedence_key(row)
        current = winners.get(hour)
        if current is not None:
            duplicates += 1
            if current[0] >= key:
                continue
        winners[hour] = (key, row)

    hours = []
    for hour in sorted(winners):
        row = winners[hour][1]
        speed, flag = assess(row.wind_speed, row.unit)
        hours.append(
            CleanHour(
                hour_utc=hour,
                wind_speed_ms=speed,
                wind_direction_deg=row.wind_direction_deg,
                flag=flag,
                version=row.version,
                raw_wind_speed=row.wind_speed,
                raw_unit=row.unit,
            )
        )
    return CleaningResult(
        hours=tuple(hours),
        duplicates_resolved=duplicates,
        rejected_rows=rejected,
        future_rows=future,
    )
