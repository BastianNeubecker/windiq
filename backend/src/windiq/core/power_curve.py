"""Turbine power from hub-height wind speed."""

from __future__ import annotations

from bisect import bisect_right

from windiq.core.models import Turbine


def power_kw(wind_speed_ms: float, turbine: Turbine) -> float:
    """Electrical power in kW at a hub-height wind speed.

    - v < cut-in or v > cut-out: 0 (both limits themselves are inside the operating range)
    - between support points: linear interpolation
    - above the last point up to cut-out: last point's value
    - below the first point (curve not starting at 0): 0
    """
    if wind_speed_ms < turbine.cut_in_ms or wind_speed_ms > turbine.cut_out_ms:
        return 0.0
    curve = turbine.power_curve
    first, last = curve[0], curve[-1]
    if wind_speed_ms < first.wind_speed_ms:
        return 0.0
    if wind_speed_ms >= last.wind_speed_ms:
        return last.power_kw
    speeds = [p.wind_speed_ms for p in curve]
    upper = bisect_right(speeds, wind_speed_ms)
    lo, hi = curve[upper - 1], curve[upper]
    share = (wind_speed_ms - lo.wind_speed_ms) / (hi.wind_speed_ms - lo.wind_speed_ms)
    return lo.power_kw + share * (hi.power_kw - lo.power_kw)
