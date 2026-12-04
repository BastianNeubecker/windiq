"""Annual energy production: window, aggregation, gap policy and result assembly.

Gap policies (all three are always computed, the configured one is the headline):

- ``measured_only``: sum of the valid hours.
- ``extrapolate``: measured sum scaled by 8760 / valid hours, i.e. every gap hour gets
  the annual mean energy per valid hour.
- ``fill`` (default): every window hour without a valid value is filled individually.
  Runs of at most ``MAX_INTERPOLATION_GAP_HOURS`` hours with a valid hour directly before
  and after (inside the window) get a linearly interpolated hub-height wind speed and their
  energy from the power curve. All other gap hours get the mean energy per valid hour of
  the same UTC calendar month, pooled over all years inside the window; if that pool has
  fewer than ``MIN_VALID_HOURS_FOR_MONTH_FILL`` hours, the annual mean per valid hour.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import MappingProxyType

from windiq.core.models import (
    CleanHour,
    CleaningResult,
    DirectionSector,
    EnergyFigures,
    GapFill,
    GapPolicy,
    LossStep,
    MastInfo,
    MonthlyYield,
    MonthPool,
    NoDataError,
    QualityFlag,
    RawMeasurement,
    SiteParams,
    Turbine,
    WindSpeedBin,
    YieldResult,
)
from windiq.core.power_curve import power_kw
from windiq.core.quality import MAX_FUTURE_SKEW, clean
from windiq.core.shear import shear_factor
from windiq.core.uncertainty import Z_P75, Z_P90, Z_P99, exceedance

HOURS_PER_YEAR = 8760
_ONE_HOUR = timedelta(hours=1)
KWH_PER_MWH = 1000.0
BIN_WIDTH_MS = 1.0
SECTOR_COUNT = 12
SECTOR_WIDTH_DEG = 360.0 / SECTOR_COUNT
DIRECTION_MIN_DEG = 0
DIRECTION_MAX_DEG = 360


def direction_is_valid(direction_deg: int | None) -> bool:
    """A direction is usable for the wind rose only within [0, 360] degrees.

    Out-of-range values (logger sentinels such as -999, or 400) are excluded from
    the wind rose instead of being wrapped into a wrong sector. They do not affect
    energy figures, which depend on wind speed only.
    """
    return direction_deg is not None and DIRECTION_MIN_DEG <= direction_deg <= DIRECTION_MAX_DEG


MIN_COVERAGE_FOR_EXTRAPOLATION = 0.9
"""Below this share of valid hours the gap-filled yield is flagged as unreliable."""

MAX_INTERPOLATION_GAP_HOURS = 3
"""Longest run of gap hours (h) that is filled by linear interpolation of the hub-height
wind speed between its two valid neighbours. Longer runs use the calendar-month mean."""

MIN_VALID_HOURS_FOR_MONTH_FILL = 168
"""Minimum valid hours (one week) a calendar-month pool needs before its mean energy per
hour fills gaps. Below it the annual mean per valid hour is used instead."""


@dataclass(frozen=True, slots=True)
class _ValidHour:
    hour: CleanHour
    speed_ms: float
    hub_speed_ms: float
    energy_mwh: float


def window_bounds(latest_hour: datetime) -> tuple[datetime, datetime]:
    """Return [start, end) covering hour starts in (latest - 8760 h, latest]."""
    end = latest_hour + timedelta(hours=1)
    return end - timedelta(hours=HOURS_PER_YEAR), end


def in_window(hours: Sequence[CleanHour]) -> tuple[datetime, datetime, tuple[CleanHour, ...]]:
    """Select the hours inside the window ending with the newest present hour (any flag)."""
    if not hours:
        raise NoDataError("no measurement hours available")
    latest = max(h.hour_utc for h in hours)
    start, end = window_bounds(latest)
    selected = tuple(h for h in hours if start <= h.hour_utc < end)
    return start, end, selected


def energy_figures(
    gross_mwh: float, site: SiteParams, rated_power_mw: float, hours: int = HOURS_PER_YEAR
) -> EnergyFigures:
    """Apply the loss chain availability -> electrical -> wake and derive P-values."""
    losses = site.losses
    chain: list[LossStep] = []
    energy = gross_mwh
    for name, fraction in (
        ("availability", losses.availability),
        ("electrical", losses.electrical),
        ("wake", losses.wake),
    ):
        energy *= 1.0 - fraction
        chain.append(LossStep(name=name, fraction=fraction, energy_after_mwh=energy))
    net = energy
    full_load_hours = net / rated_power_mw
    return EnergyFigures(
        gross_mwh=gross_mwh,
        loss_chain=tuple(chain),
        net_mwh=net,
        p50_mwh=net,
        p75_mwh=exceedance(net, site.uncertainty, Z_P75),
        p90_mwh=exceedance(net, site.uncertainty, Z_P90),
        p99_mwh=exceedance(net, site.uncertainty, Z_P99),
        full_load_hours=full_load_hours,
        capacity_factor=full_load_hours / hours,
    )


def extrapolate_gross(gross_measured_mwh: float, valid_hours: int) -> float:
    """Scale measured energy to a full year; 0 when no hour is valid."""
    if valid_hours == 0:
        return 0.0
    return gross_measured_mwh * HOURS_PER_YEAR / valid_hours


def sector_index(direction_deg: float) -> int:
    """12 sectors of 30 deg, sector 0 centred on north: [345, 15)."""
    shifted = (direction_deg % 360.0 + SECTOR_WIDTH_DEG / 2) % 360.0
    return int(shifted // SECTOR_WIDTH_DEG) % SECTOR_COUNT


def bin_index(speed_ms: float) -> int:
    """1 m/s bins centred on integers: bin k covers [k - 0.5, k + 0.5)."""
    return math.floor(speed_ms / BIN_WIDTH_MS + 0.5)


def _months(start: datetime, end: datetime) -> list[str]:
    months: list[str] = []
    year, month = start.year, start.month
    last = end - timedelta(hours=1)
    while (year, month) <= (last.year, last.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _month_key(hour_utc: datetime) -> str:
    return f"{hour_utc.year:04d}-{hour_utc.month:02d}"


def _monthly(
    valid: Sequence[_ValidHour],
    filled: Mapping[str, Sequence[float]],
    start: datetime,
    end: datetime,
) -> tuple[MonthlyYield, ...]:
    energy: defaultdict[str, list[float]] = defaultdict(list)
    for v in valid:
        energy[_month_key(v.hour.hour_utc)].append(v.energy_mwh)
    return tuple(
        MonthlyYield(
            month=m,
            valid_hours=len(energy[m]),
            gross_measured_mwh=math.fsum(energy[m]),
            filled_hours=len(filled.get(m, ())),
            filled_mwh=math.fsum(filled.get(m, ())),
        )
        for m in _months(start, end)
    )


def _month_pools(valid: Sequence[_ValidHour]) -> tuple[MonthPool, ...]:
    """Mean energy per valid hour for each calendar month, pooled across years."""
    energy: defaultdict[int, list[float]] = defaultdict(list)
    for v in valid:
        energy[v.hour.hour_utc.month].append(v.energy_mwh)
    return tuple(
        MonthPool(
            calendar_month=m,
            valid_hours=len(energy[m]),
            mean_energy_mwh=math.fsum(energy[m]) / len(energy[m]) if energy[m] else None,
            fallback=len(energy[m]) < MIN_VALID_HOURS_FOR_MONTH_FILL,
        )
        for m in range(1, 13)
    )


def fill_gaps(
    valid: Sequence[_ValidHour], start: datetime, turbine: Turbine
) -> tuple[GapFill, dict[str, list[float]]]:
    """Fill every window hour without a valid value (see module docstring).

    Returns the breakdown and the filled energy per gap hour grouped by ``YYYY-MM``.
    """
    hub: list[float | None] = [None] * HOURS_PER_YEAR
    for v in valid:
        hub[(v.hour.hour_utc - start) // _ONE_HOUR] = v.hub_speed_ms
    pools = _month_pools(valid)
    annual_mean = math.fsum(v.energy_mwh for v in valid) / len(valid) if valid else None

    interpolated: list[float] = []
    month_filled: list[float] = []
    fallback: list[float] = []
    by_month: defaultdict[str, list[float]] = defaultdict(list)
    i = 0
    while i < HOURS_PER_YEAR:
        if hub[i] is not None:
            i += 1
            continue
        j = i
        while j < HOURS_PER_YEAR and hub[j] is None:
            j += 1
        # Gap run [i, j). Neighbours only count inside the window.
        before = hub[i - 1] if i > 0 else None
        after = hub[j] if j < HOURS_PER_YEAR else None
        length = j - i
        for k in range(i, j):
            hour_utc = start + k * _ONE_HOUR
            if before is not None and after is not None and length <= MAX_INTERPOLATION_GAP_HOURS:
                speed = before + (after - before) * (k - i + 1) / (length + 1)
                energy = power_kw(speed, turbine) / KWH_PER_MWH
                interpolated.append(energy)
            else:
                pool = pools[hour_utc.month - 1]
                if pool.fallback or pool.mean_energy_mwh is None:
                    energy = annual_mean or 0.0
                    fallback.append(energy)
                else:
                    energy = pool.mean_energy_mwh
                month_filled.append(energy)
            by_month[_month_key(hour_utc)].append(energy)
        i = j

    breakdown = GapFill(
        interpolated_hours=len(interpolated),
        interpolated_mwh=math.fsum(interpolated),
        month_filled_hours=len(month_filled),
        month_filled_mwh=math.fsum(month_filled),
        fallback_hours=len(fallback),
        fallback_mwh=math.fsum(fallback),
        annual_mean_energy_mwh=annual_mean,
        month_pools=pools,
    )
    return breakdown, dict(by_month)


def _bins(valid: Sequence[_ValidHour]) -> tuple[WindSpeedBin, ...]:
    if not valid:
        return ()
    energy: defaultdict[int, list[float]] = defaultdict(list)
    for v in valid:
        energy[bin_index(v.hub_speed_ms)].append(v.energy_mwh)
    total = len(valid)
    result = []
    for k in range(max(energy) + 1):
        center = k * BIN_WIDTH_MS
        result.append(
            WindSpeedBin(
                center_ms=center,
                lower_ms=max(0.0, center - BIN_WIDTH_MS / 2),
                upper_ms=center + BIN_WIDTH_MS / 2,
                hours=len(energy[k]),
                frequency=len(energy[k]) / total,
                energy_mwh=math.fsum(energy[k]),
            )
        )
    return tuple(result)


def _wind_rose(valid: Sequence[_ValidHour]) -> tuple[DirectionSector, ...]:
    members: defaultdict[int, list[_ValidHour]] = defaultdict(list)
    for v in valid:
        direction = v.hour.wind_direction_deg
        if direction is not None and direction_is_valid(direction):
            members[sector_index(direction)].append(v)
    total = sum(len(m) for m in members.values())
    sectors = []
    for i in range(SECTOR_COUNT):
        group = members[i]
        center = i * SECTOR_WIDTH_DEG
        sectors.append(
            DirectionSector(
                index=i,
                center_deg=center,
                start_deg=(center - SECTOR_WIDTH_DEG / 2) % 360.0,
                end_deg=center + SECTOR_WIDTH_DEG / 2,
                hours=len(group),
                frequency=len(group) / total if total else 0.0,
                energy_mwh=math.fsum(v.energy_mwh for v in group),
                mean_wind_speed_hub_ms=(
                    math.fsum(v.hub_speed_ms for v in group) / len(group) if group else None
                ),
            )
        )
    return tuple(sectors)


def aggregate(
    cleaning: CleaningResult,
    mast: MastInfo,
    turbine: Turbine,
    site: SiteParams,
    gap_policy: GapPolicy = GapPolicy.FILL,
) -> YieldResult:
    """Compute the yield from already cleaned hours."""
    start, end, hours = in_window(cleaning.hours)
    factor = shear_factor(mast.measurement_height_m, turbine.hub_height_m, site.shear_exponent)

    valid: list[_ValidHour] = []
    for h in hours:
        if h.wind_speed_ms is None or not h.is_valid:
            continue
        hub = h.wind_speed_ms * factor
        valid.append(_ValidHour(h, h.wind_speed_ms, hub, power_kw(hub, turbine) / KWH_PER_MWH))

    valid_hours = len(valid)
    gross_measured = math.fsum(v.energy_mwh for v in valid)
    gross_extrapolated = extrapolate_gross(gross_measured, valid_hours)
    gap_fill, filled_by_month = fill_gaps(valid, start, turbine)
    gross_filled = gross_measured + gap_fill.filled_mwh
    counts = Counter(h.flag for h in hours)
    # Future rows lie outside the window; they are reported here so they stay visible.
    counts[QualityFlag.FUTURE_TIMESTAMP] += cleaning.future_rows
    coverage = valid_hours / HOURS_PER_YEAR
    coverage_sufficient = coverage >= MIN_COVERAGE_FOR_EXTRAPOLATION
    warnings: list[str] = []
    if not coverage_sufficient:
        warnings.append(
            f"coverage {coverage:.1%} is below {MIN_COVERAGE_FOR_EXTRAPOLATION:.0%}: "
            "the yield filled up to a full year is not representative"
        )
    if cleaning.future_rows:
        warnings.append(
            f"{cleaning.future_rows} row(s) with a timestamp more than "
            f"{MAX_FUTURE_SKEW.total_seconds() / 3600:g} h in the future were ignored"
        )

    return YieldResult(
        window_start=start,
        window_end=end,
        hours_in_window=HOURS_PER_YEAR,
        hours_present=len(hours),
        valid_hours=valid_hours,
        coverage=coverage,
        gap_policy=gap_policy,
        gross_measured_mwh=gross_measured,
        gross_extrapolated_mwh=gross_extrapolated,
        gross_filled_mwh=gross_filled,
        measured_only=energy_figures(gross_measured, site, turbine.rated_power_mw),
        extrapolated=energy_figures(gross_extrapolated, site, turbine.rated_power_mw),
        filled=energy_figures(gross_filled, site, turbine.rated_power_mw),
        gap_fill=gap_fill,
        mean_wind_speed_measured_ms=(
            math.fsum(v.speed_ms for v in valid) / valid_hours if valid else None
        ),
        mean_wind_speed_hub_ms=(
            math.fsum(v.hub_speed_ms for v in valid) / valid_hours if valid else None
        ),
        flag_counts=MappingProxyType({flag: counts.get(flag, 0) for flag in QualityFlag}),
        duplicates_resolved=cleaning.duplicates_resolved,
        rejected_rows=cleaning.rejected_rows,
        monthly=_monthly(valid, filled_by_month, start, end),
        bins=_bins(valid),
        wind_rose=_wind_rose(valid),
        hours=hours,
        future_rows=cleaning.future_rows,
        coverage_sufficient=coverage_sufficient,
        warnings=tuple(warnings),
    )


def compute_yield(
    measurements: Iterable[RawMeasurement],
    mast: MastInfo,
    turbine: Turbine,
    site: SiteParams,
    gap_policy: GapPolicy = GapPolicy.FILL,
    *,
    now: datetime | None = None,
) -> YieldResult:
    """Public entry point: raw rows and master data in, complete yield result out.

    ``now`` enables the future-timestamp guard (see ``core.quality.MAX_FUTURE_SKEW``).
    Raises NoDataError if no row has a usable timestamp.
    """
    return aggregate(clean(measurements, now=now), mast, turbine, site, gap_policy)
