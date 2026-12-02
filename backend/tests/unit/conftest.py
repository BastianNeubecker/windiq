"""Shared fixtures for core unit tests."""

from __future__ import annotations

import pytest

from windiq.core import Losses, MastInfo, PowerCurvePoint, RawMeasurement, SiteParams, Turbine

# Power curve of the reference turbine as served by the API (version 49).
REFERENCE_CURVE_KW = (
    0, 0, 0, 55, 180, 385, 680, 1053, 1550, 2126, 2780, 3250, 3520, 3590,
    *([3600] * 12),
)  # fmt: skip


def make_turbine(
    curve: tuple[tuple[float, float], ...],
    rated_kw: float = 3600.0,
    hub_m: float = 140.0,
    cut_in: float = 3.0,
    cut_out: float = 25.0,
) -> Turbine:
    return Turbine(
        rated_power_kw=rated_kw,
        hub_height_m=hub_m,
        cut_in_ms=cut_in,
        cut_out_ms=cut_out,
        power_curve=tuple(PowerCurvePoint(v, p) for v, p in curve),
    )


@pytest.fixture
def reference_turbine() -> Turbine:
    return make_turbine(tuple((float(v), float(p)) for v, p in enumerate(REFERENCE_CURVE_KW)))


@pytest.fixture
def reference_site() -> SiteParams:
    return SiteParams(
        shear_exponent=0.2,
        losses=Losses(availability=0.03, electrical=0.02, wake=0.06),
        uncertainty=0.10,
    )


@pytest.fixture
def reference_mast() -> MastInfo:
    return MastInfo(measurement_height_m=100.0, mast_id="WIQ-MM-01")


def raw(
    timestamp: str = "2026-01-01T00:00:00Z",
    wind_speed: float | int | str | None = 5.0,
    unit: str = "m/s",
    direction: int | None = 270,
    version: int = 1,
    updated_at: str = "2026-01-01T00:05:00Z",
) -> RawMeasurement:
    return RawMeasurement(
        timestamp=timestamp,
        wind_speed=wind_speed,
        unit=unit,
        wind_direction_deg=direction,
        version=version,
        updated_at=updated_at,
    )
