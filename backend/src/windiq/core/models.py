"""Immutable domain types for the yield calculation.

All energies are MWh, powers kW, speeds m/s, heights m, fractions 0..1.
Values are unrounded floats; rounding belongs to the presentation layer.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

type RawWindSpeed = float | int | str | None


class GapPolicy(StrEnum):
    """How missing hours are treated for the headline figure.

    All three variants are always computed; the policy only selects the headline.
    """

    FILL = "fill"
    """Interpolate short gaps, fill the rest with the calendar-month mean (default)."""
    EXTRAPOLATE = "extrapolate"
    """Scale the measured sum by 8760 / valid hours (fills every gap with the annual mean)."""
    MEASURED_ONLY = "measured_only"
    """Sum of measured hours only, no gap filling."""


class QualityFlag(StrEnum):
    """Quality classification of one hourly value. Exactly one flag per hour."""

    OK = "ok"
    CONVERTED_UNIT = "converted_unit"
    PARSED_STRING = "parsed_string"
    MISSING = "missing"
    SENTINEL = "sentinel"
    NEGATIVE = "negative"
    IMPLAUSIBLE = "implausible"
    UNKNOWN_UNIT = "unknown_unit"
    UNPARSEABLE = "unparseable"
    FUTURE_TIMESTAMP = "future_timestamp"
    """Timestamp lies further in the future than the allowed clock skew; never valid."""

    @property
    def is_valid(self) -> bool:
        """True for values usable in the energy calculation."""
        return self in VALID_FLAGS


VALID_FLAGS: frozenset[QualityFlag] = frozenset(
    {QualityFlag.OK, QualityFlag.CONVERTED_UNIT, QualityFlag.PARSED_STRING}
)


class InvalidInputError(ValueError):
    """Master data violates a domain invariant."""


class NoDataError(ValueError):
    """No usable measurement hour exists, so no window can be built."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise InvalidInputError(message)


def _finite(value: float) -> bool:
    return math.isfinite(value)


@dataclass(frozen=True, slots=True)
class RawMeasurement:
    """One measurement row exactly as delivered by a source."""

    timestamp: str
    wind_speed: RawWindSpeed
    unit: str
    wind_direction_deg: int | None
    version: int
    updated_at: str


@dataclass(frozen=True, slots=True)
class MastInfo:
    """Met mast master data relevant for the calculation."""

    measurement_height_m: float
    mast_id: str = ""

    def __post_init__(self) -> None:
        _require(
            _finite(self.measurement_height_m) and self.measurement_height_m > 0,
            "measurement height must be > 0",
        )


@dataclass(frozen=True, slots=True)
class PowerCurvePoint:
    """One support point of the power curve (speed at hub height)."""

    wind_speed_ms: float
    power_kw: float


@dataclass(frozen=True, slots=True)
class Turbine:
    """Turbine master data. The power curve is sorted on construction."""

    rated_power_kw: float
    hub_height_m: float
    cut_in_ms: float
    cut_out_ms: float
    power_curve: tuple[PowerCurvePoint, ...]

    def __post_init__(self) -> None:
        _require(
            _finite(self.rated_power_kw) and self.rated_power_kw > 0, "rated power must be > 0"
        )
        _require(_finite(self.hub_height_m) and self.hub_height_m > 0, "hub height must be > 0")
        _require(
            _finite(self.cut_in_ms) and _finite(self.cut_out_ms) and self.cut_in_ms >= 0,
            "cut-in must be finite and >= 0",
        )
        _require(self.cut_in_ms < self.cut_out_ms, "cut-in must be below cut-out")
        _require(len(self.power_curve) >= 2, "power curve needs at least two points")
        curve = tuple(sorted(self.power_curve, key=lambda p: p.wind_speed_ms))
        for point in curve:
            _require(
                _finite(point.wind_speed_ms) and point.wind_speed_ms >= 0,
                "power curve speeds must be finite and >= 0",
            )
            _require(
                _finite(point.power_kw) and point.power_kw >= 0,
                "power curve values must be finite and >= 0",
            )
        speeds = [p.wind_speed_ms for p in curve]
        _require(len(set(speeds)) == len(speeds), "power curve speeds must be unique")
        object.__setattr__(self, "power_curve", curve)

    @property
    def rated_power_mw(self) -> float:
        return self.rated_power_kw / 1000.0


@dataclass(frozen=True, slots=True)
class Losses:
    """Loss fractions applied multiplicatively to gross energy."""

    availability: float
    electrical: float
    wake: float

    def __post_init__(self) -> None:
        for name in ("availability", "electrical", "wake"):
            value = getattr(self, name)
            _require(_finite(value) and 0 <= value < 1, f"loss {name} must be in [0, 1)")


@dataclass(frozen=True, slots=True)
class SiteParams:
    """Site parameters: shear exponent, losses, total uncertainty."""

    shear_exponent: float
    losses: Losses
    uncertainty: float

    def __post_init__(self) -> None:
        _require(_finite(self.shear_exponent), "shear exponent must be finite")
        _require(
            _finite(self.uncertainty) and 0 <= self.uncertainty < 1,
            "uncertainty must be in [0, 1)",
        )


@dataclass(frozen=True, slots=True)
class CleanHour:
    """The current value of one UTC measurement hour after quality checks.

    ``wind_speed_ms`` is set only for valid flags; the raw value is kept for audit.
    """

    hour_utc: datetime
    wind_speed_ms: float | None
    wind_direction_deg: int | None
    flag: QualityFlag
    version: int
    raw_wind_speed: RawWindSpeed
    raw_unit: str

    @property
    def is_valid(self) -> bool:
        return self.flag.is_valid


@dataclass(frozen=True, slots=True)
class CleaningResult:
    """Output of quality processing: one CleanHour per UTC hour, sorted by hour."""

    hours: tuple[CleanHour, ...]
    duplicates_resolved: int
    rejected_rows: int
    future_rows: int = 0
    """Rows dropped because their timestamp lies too far in the future."""


@dataclass(frozen=True, slots=True)
class LossStep:
    """Energy after applying one loss factor."""

    name: str
    fraction: float
    energy_after_mwh: float


@dataclass(frozen=True, slots=True)
class EnergyFigures:
    """Gross-to-net chain and exceedance values for one gap policy."""

    gross_mwh: float
    loss_chain: tuple[LossStep, ...]
    net_mwh: float
    p50_mwh: float
    p75_mwh: float
    p90_mwh: float
    p99_mwh: float
    full_load_hours: float
    capacity_factor: float


@dataclass(frozen=True, slots=True)
class MonthlyYield:
    """Gross energy per UTC calendar month (``YYYY-MM``) inside the window.

    ``filled_*`` are the gap hours of this month and the energy the fill policy assigns
    to them (interpolated plus month-filled); measured plus filled is the month's share of
    the gap-filled gross energy.
    """

    month: str
    valid_hours: int
    gross_measured_mwh: float
    filled_hours: int = 0
    filled_mwh: float = 0.0


@dataclass(frozen=True, slots=True)
class MonthPool:
    """Valid hours of one calendar month (1-12) pooled across all years in the window.

    ``mean_energy_mwh`` is the mean gross energy per valid hour of the pool, ``None`` when
    the pool is empty. ``fallback`` is True when the pool is too small and gaps of this
    calendar month were filled with the annual mean instead.
    """

    calendar_month: int
    valid_hours: int
    mean_energy_mwh: float | None
    fallback: bool


@dataclass(frozen=True, slots=True)
class GapFill:
    """Breakdown of the ``fill`` gap policy. Hours count gap hours of the window.

    ``month_filled_*`` include the ``fallback_*`` hours that used the annual mean because
    their calendar month had too few valid hours.
    """

    interpolated_hours: int
    interpolated_mwh: float
    month_filled_hours: int
    month_filled_mwh: float
    fallback_hours: int
    fallback_mwh: float
    annual_mean_energy_mwh: float | None
    month_pools: tuple[MonthPool, ...]

    @property
    def filled_hours(self) -> int:
        return self.interpolated_hours + self.month_filled_hours

    @property
    def filled_mwh(self) -> float:
        return self.interpolated_mwh + self.month_filled_mwh


@dataclass(frozen=True, slots=True)
class WindSpeedBin:
    """Hub-height speed bin [lower, upper) of 1 m/s width, centred on ``center_ms``."""

    center_ms: float
    lower_ms: float
    upper_ms: float
    hours: int
    frequency: float
    energy_mwh: float


@dataclass(frozen=True, slots=True)
class DirectionSector:
    """Wind rose sector [start_deg, end_deg) (wrapping at 360), centred on ``center_deg``."""

    index: int
    center_deg: float
    start_deg: float
    end_deg: float
    hours: int
    frequency: float
    energy_mwh: float
    mean_wind_speed_hub_ms: float | None


@dataclass(frozen=True, slots=True)
class YieldResult:
    """Complete result of one yield calculation.

    The window covers the half-open interval [window_start, window_end): hour starts
    in (latest - 8760 h, latest], where latest is the newest measurement hour.
    """

    window_start: datetime
    window_end: datetime
    hours_in_window: int
    hours_present: int
    valid_hours: int
    coverage: float
    gap_policy: GapPolicy
    gross_measured_mwh: float
    gross_extrapolated_mwh: float
    gross_filled_mwh: float
    measured_only: EnergyFigures
    extrapolated: EnergyFigures
    filled: EnergyFigures
    gap_fill: GapFill
    mean_wind_speed_measured_ms: float | None
    mean_wind_speed_hub_ms: float | None
    flag_counts: Mapping[QualityFlag, int]
    duplicates_resolved: int
    rejected_rows: int
    monthly: tuple[MonthlyYield, ...]
    bins: tuple[WindSpeedBin, ...]
    wind_rose: tuple[DirectionSector, ...]
    hours: tuple[CleanHour, ...] = field(repr=False)
    future_rows: int = 0
    coverage_sufficient: bool = True
    """False when coverage is below the minimum for a trustworthy gap filling."""
    warnings: tuple[str, ...] = ()

    @property
    def headline(self) -> EnergyFigures:
        """Figures selected by the configured gap policy."""
        if self.gap_policy is GapPolicy.MEASURED_ONLY:
            return self.measured_only
        if self.gap_policy is GapPolicy.EXTRAPOLATE:
            return self.extrapolated
        return self.filled

    @property
    def gross_mwh(self) -> float:
        return self.headline.gross_mwh

    @property
    def net_mwh(self) -> float:
        return self.headline.net_mwh

    @property
    def p50_mwh(self) -> float:
        return self.headline.p50_mwh

    @property
    def p90_mwh(self) -> float:
        return self.headline.p90_mwh
