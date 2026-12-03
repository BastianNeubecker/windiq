"""Wind speed unit handling."""

from __future__ import annotations

from enum import StrEnum

KMH_PER_MS = 3.6
"""1 m/s equals 3.6 km/h."""


class SpeedUnit(StrEnum):
    """Supported wind speed units."""

    METERS_PER_SECOND = "m/s"
    KILOMETERS_PER_HOUR = "km/h"


def parse_unit(unit: str | None) -> SpeedUnit | None:
    """Return the unit for a raw label (case and surrounding whitespace ignored), else None."""
    if unit is None:
        return None
    try:
        return SpeedUnit(unit.strip().lower())
    except ValueError:
        return None


def kmh_to_ms(value: float) -> float:
    return value / KMH_PER_MS


def ms_to_kmh(value: float) -> float:
    return value * KMH_PER_MS


def to_ms(value: float, unit: SpeedUnit) -> float:
    """Convert a speed in ``unit`` to m/s."""
    if unit is SpeedUnit.KILOMETERS_PER_HOUR:
        return kmh_to_ms(value)
    return value
