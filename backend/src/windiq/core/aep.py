"""Annual energy production: window, aggregation, gap policy and result assembly."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import MappingProxyType

from windiq.core.models import (
    CleanHour,
    CleaningResult,
    DirectionSector,
    EnergyFigures,
    GapPolicy,
    LossStep,
    MastInfo,
    MonthlyYield,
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
"""Below this share of valid hours the extrapolated yield is flagged as unreliable."""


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


def _monthly(
    valid: Sequence[_ValidHour], start: datetime, end: datetime
) -> tuple[MonthlyYield, ...]:
    energy: defaultdict[str, list[float]] = defaultdict(list)
    for v in valid:
        energy[f"{v.hour.hour_utc.year:04d}-{v.hour.hour_utc.month:02d}"].append(v.energy_mwh)
    return tuple(
        MonthlyYield(month=m, valid_hours=len(energy[m]), gross_measured_mwh=math.fsum(energy[m]))
        for m in _months(start, end)
    )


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
    gap_policy: GapPolicy = GapPolicy.EXTRAPOLATE,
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
    counts = Counter(h.flag for h in hours)
    # Future rows lie outside the window; they are reported here so they stay visible.
    counts[QualityFlag.FUTURE_TIMESTAMP] += cleaning.future_rows
    coverage = valid_hours / HOURS_PER_YEAR
    coverage_sufficient = coverage >= MIN_COVERAGE_FOR_EXTRAPOLATION
    warnings: list[str] = []
    if not coverage_sufficient:
        warnings.append(
            f"coverage {coverage:.1%} is below {MIN_COVERAGE_FOR_EXTRAPOLATION:.0%}: "
            "the extrapolated yield is not representative of a full year"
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
        measured_only=energy_figures(gross_measured, site, turbine.rated_power_mw),
        extrapolated=energy_figures(gross_extrapolated, site, turbine.rated_power_mw),
        mean_wind_speed_measured_ms=(
            math.fsum(v.speed_ms for v in valid) / valid_hours if valid else None
        ),
        mean_wind_speed_hub_ms=(
            math.fsum(v.hub_speed_ms for v in valid) / valid_hours if valid else None
        ),
        flag_counts=MappingProxyType({flag: counts.get(flag, 0) for flag in QualityFlag}),
        duplicates_resolved=cleaning.duplicates_resolved,
        rejected_rows=cleaning.rejected_rows,
        monthly=_monthly(valid, start, end),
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
    gap_policy: GapPolicy = GapPolicy.EXTRAPOLATE,
    *,
    now: datetime | None = None,
) -> YieldResult:
    """Public entry point: raw rows and master data in, complete yield result out.

    ``now`` enables the future-timestamp guard (see ``core.quality.MAX_FUTURE_SKEW``).
    Raises NoDataError if no row has a usable timestamp.
    """
    return aggregate(clean(measurements, now=now), mast, turbine, site, gap_policy)
