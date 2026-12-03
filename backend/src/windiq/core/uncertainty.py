"""Exceedance probabilities from a normally distributed total uncertainty."""

from __future__ import annotations

Z_P75 = 0.674
Z_P90 = 1.282
Z_P99 = 2.326


def exceedance(p50_mwh: float, uncertainty: float, z: float) -> float:
    """Energy exceeded with the probability belonging to ``z``: P50 * (1 - z * U), floored at 0."""
    if p50_mwh < 0 or uncertainty < 0 or z < 0:
        raise ValueError("p50, uncertainty and z must be >= 0")
    return max(0.0, p50_mwh * (1.0 - z * uncertainty))


def p90(p50_mwh: float, uncertainty: float) -> float:
    return exceedance(p50_mwh, uncertainty, Z_P90)
