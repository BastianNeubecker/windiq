"""Property-based tests for core invariants."""

import random
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from windiq.core import (
    GapPolicy,
    Losses,
    MastInfo,
    RawMeasurement,
    SiteParams,
    Turbine,
    clean,
    compute_yield,
)
from windiq.core.power_curve import power_kw
from windiq.core.uncertainty import Z_P75, Z_P90, Z_P99, exceedance
from windiq.core.units import kmh_to_ms, ms_to_kmh

from .conftest import make_turbine, raw

speeds = st.floats(min_value=0.0, max_value=60.0, allow_nan=False)
fractions = st.floats(min_value=0.0, max_value=0.99, allow_nan=False)


@st.composite
def monotone_turbines(draw: st.DrawFn) -> Turbine:
    """Curves with non-decreasing power up to rated, then constant up to cut-out."""
    n = draw(st.integers(min_value=2, max_value=12))
    increments = draw(st.lists(st.floats(0.0, 800.0), min_size=n, max_size=n))
    powers: list[float] = []
    total = 0.0
    for inc in increments:
        total += inc
        powers.append(total)
    rated = max(powers[-1], 1.0)
    cut_in = draw(st.floats(0.0, 4.0))
    curve = tuple((float(i), p) for i, p in enumerate(powers))
    cut_out = draw(st.floats(min_value=max(cut_in + 0.5, n - 1.0), max_value=30.0))
    return make_turbine(curve, rated_kw=rated, cut_in=cut_in, cut_out=cut_out)


@given(monotone_turbines(), speeds, speeds)
def test_power_monotone_within_operating_range(turbine: Turbine, a: float, b: float) -> None:
    lo, hi = sorted((a, b))
    if lo < turbine.cut_in_ms or hi > turbine.cut_out_ms:
        return
    assert power_kw(lo, turbine) <= power_kw(hi, turbine) + 1e-9
    assert power_kw(hi, turbine) <= turbine.rated_power_kw + 1e-9


@given(monotone_turbines(), speeds)
def test_power_non_negative(turbine: Turbine, v: float) -> None:
    assert power_kw(v, turbine) >= 0.0


@given(st.floats(min_value=0.0, max_value=1e6, allow_nan=False))
def test_kmh_round_trip(v: float) -> None:
    assert kmh_to_ms(ms_to_kmh(v)) == pytest.approx(v, rel=1e-12, abs=1e-12)
    assert ms_to_kmh(kmh_to_ms(v)) == pytest.approx(v, rel=1e-12, abs=1e-12)


@given(st.floats(0.0, 1e6), fractions)
def test_p_values_ordered(p50: float, u: float) -> None:
    p75, p90, p99 = (exceedance(p50, u, z) for z in (Z_P75, Z_P90, Z_P99))
    assert 0.0 <= p99 <= p90 <= p75 <= p50


raw_values = st.one_of(
    st.none(),
    st.floats(min_value=-1000, max_value=100, allow_nan=False),
    st.sampled_from(["5,5", "7.1", "abc", "-999", ""]),
)
offsets = st.sampled_from(["Z", "+00:00", "+02:00", "-05:00"])
BASE = datetime(2026, 6, 1, tzinfo=UTC)


@st.composite
def measurement_rows(draw: st.DrawFn) -> RawMeasurement:
    hour = BASE + timedelta(hours=draw(st.integers(0, 6)))
    offset = draw(offsets)
    shift = {"Z": 0, "+00:00": 0, "+02:00": 2, "-05:00": -5}[offset]
    local = (hour + timedelta(hours=shift)).replace(tzinfo=None).isoformat()
    updated = BASE + timedelta(minutes=draw(st.integers(0, 5)))
    return raw(
        timestamp=local + offset,
        wind_speed=draw(raw_values),
        unit=draw(st.sampled_from(["m/s", "km/h", "kn"])),
        direction=draw(st.one_of(st.none(), st.integers(0, 359))),
        version=draw(st.integers(1, 3)),
        updated_at=updated.isoformat(),
    )


@given(st.lists(measurement_rows(), min_size=1, max_size=25), st.randoms())
def test_duplicate_resolution_order_independent(
    rows: list[RawMeasurement], rnd: random.Random
) -> None:
    shuffled = list(rows)
    rnd.shuffle(shuffled)
    a, b = clean(rows), clean(shuffled)
    assert a == b
    assert len(a.hours) == len({h.hour_utc for h in a.hours})
    assert a.duplicates_resolved == len(rows) - len(a.hours)


@given(st.lists(measurement_rows(), min_size=1, max_size=25))
def test_winner_has_highest_version(rows: list[RawMeasurement]) -> None:
    result = clean(rows)
    for hour in result.hours:
        candidates = [
            r.version for r in rows if datetime.fromisoformat(r.timestamp) == hour.hour_utc
        ]
        assert hour.version == max(candidates)


@settings(max_examples=50)
@given(
    st.lists(measurement_rows(), min_size=1, max_size=25),
    monotone_turbines(),
    fractions,
    fractions,
    fractions,
    st.floats(0.0, 0.5),
    st.sampled_from(list(GapPolicy)),
)
def test_energy_non_negative_and_p90_le_p50(
    rows: list[RawMeasurement],
    turbine: Turbine,
    avail: float,
    elec: float,
    wake: float,
    u: float,
    policy: GapPolicy,
) -> None:
    site = SiteParams(shear_exponent=0.2, losses=Losses(avail, elec, wake), uncertainty=u)
    r = compute_yield(rows, MastInfo(100.0), turbine, site, policy)
    for figures in (r.measured_only, r.extrapolated):
        assert figures.gross_mwh >= 0
        assert 0 <= figures.net_mwh <= figures.gross_mwh + 1e-9
        assert 0 <= figures.p90_mwh <= figures.p50_mwh
    assert r.gross_measured_mwh <= r.gross_extrapolated_mwh + 1e-9
    assert 0 <= r.coverage <= 1
    assert all(b.energy_mwh >= 0 for b in r.bins)
