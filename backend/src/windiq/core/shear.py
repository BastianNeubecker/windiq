"""Vertical wind shear extrapolation (power law)."""

from __future__ import annotations

import math


def shear_factor(measurement_height_m: float, hub_height_m: float, alpha: float) -> float:
    """Return (h_hub / h_meas) ** alpha."""
    if measurement_height_m <= 0 or hub_height_m <= 0:
        raise ValueError("heights must be > 0")
    return math.pow(hub_height_m / measurement_height_m, alpha)


def to_hub_height(
    wind_speed_ms: float, measurement_height_m: float, hub_height_m: float, alpha: float
) -> float:
    """Extrapolate a measured speed to hub height: v_hub = v * (h_hub / h_meas) ** alpha."""
    return wind_speed_ms * shear_factor(measurement_height_m, hub_height_m, alpha)
