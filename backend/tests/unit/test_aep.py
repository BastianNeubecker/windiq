from datetime import UTC, datetime, timedelta

import pytest

from windiq.core import (
    GapPolicy,
    Losses,
    MastInfo,
    NoDataError,
    QualityFlag,
    RawMeasurement,
    SiteParams,
    Turbine,
    compute_yield,
)
from windiq.core.aep import (
    HOURS_PER_YEAR,
    bin_index,
    direction_is_valid,
    energy_figures,
    extrapolate_gross,
    sector_index,
    window_bounds,
)

from .conftest import make_turbine, raw

# Hub = 2 x measured speed: alpha 0.5, mast 100 m, hub 400 m.
MAST = MastInfo(measurement_height_m=100.0)
NO_LOSS_SITE = SiteParams(shear_exponent=0.5, losses=Losses(0.0, 0.0, 0.0), uncertainty=0.1)


@pytest.fixture
def turbine() -> Turbine:
    return make_turbine(
        ((3.0, 100.0), (5.0, 500.0), (10.0, 2000.0)), rated_kw=2000.0, hub_m=400.0, cut_out=20.0
    )


def hourly(
    start: datetime, speeds: list[float | str | None], direction: int = 270
) -> list[RawMeasurement]:
    return [
        raw(timestamp=(start + timedelta(hours=i)).isoformat(), wind_speed=s, direction=direction)
        for i, s in enumerate(speeds)
    ]


T0 = datetime(2026, 3, 1, tzinfo=UTC)


def test_window_bounds() -> None:
    latest = datetime(2026, 1, 1, 12, tzinfo=UTC)
    start, end = window_bounds(latest)
    assert end == latest + timedelta(hours=1)
    assert start == datetime(2025, 1, 1, 13, tzinfo=UTC)
    assert (end - start) == timedelta(hours=HOURS_PER_YEAR)


def test_window_lower_bound_exclusive_upper_inclusive(turbine: Turbine) -> None:
    latest = datetime(2026, 1, 1, 12, tzinfo=UTC)
    rows = [
        raw(timestamp=latest.isoformat(), wind_speed=5.0),  # included (latest)
        raw(timestamp=(latest - timedelta(hours=8759)).isoformat(), wind_speed=5.0),  # included
        raw(timestamp=(latest - timedelta(hours=8760)).isoformat(), wind_speed=5.0),  # excluded
    ]
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert result.valid_hours == 2
    assert result.hours_present == 2
    assert result.gross_measured_mwh == pytest.approx(4.0)
    assert result.window_start == latest - timedelta(hours=8759)
    assert result.window_end == latest + timedelta(hours=1)


def test_window_ends_at_newest_hour_even_if_invalid(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0, None])
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert result.window_end == T0 + timedelta(hours=2)


def test_energy_per_hour_and_cut_edges(turbine: Turbine) -> None:
    # hub speeds: 4 -> 300 kW, 10 -> 2000, 1.4 -> 0 (< cut-in), 20 -> 2000 (= cut-out), 24 -> 0
    rows = hourly(T0, [2.0, 5.0, 0.7, 10.0, 12.0])
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert result.valid_hours == 5
    assert result.gross_measured_mwh == pytest.approx(0.3 + 2.0 + 0 + 2.0 + 0)
    assert result.mean_wind_speed_measured_ms == pytest.approx(29.7 / 5)
    assert result.mean_wind_speed_hub_ms == pytest.approx(2 * 29.7 / 5)


def test_gap_policy_both_figures_always_computed(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0, 5.0, None, 5.0])  # 3 valid hours of 2 MWh each
    extra = compute_yield(rows, MAST, turbine, NO_LOSS_SITE, GapPolicy.EXTRAPOLATE)
    meas = compute_yield(rows, MAST, turbine, NO_LOSS_SITE, GapPolicy.MEASURED_ONLY)
    for r in (extra, meas):
        assert r.gross_measured_mwh == pytest.approx(6.0)
        assert r.gross_extrapolated_mwh == pytest.approx(6.0 * 8760 / 3)
        assert r.measured_only.gross_mwh == pytest.approx(6.0)
        assert r.extrapolated.gross_mwh == pytest.approx(17520.0)
        assert r.coverage == pytest.approx(3 / 8760)
    assert extra.gross_mwh == pytest.approx(17520.0)
    assert extra.headline is extra.extrapolated
    assert meas.gross_mwh == pytest.approx(6.0)
    assert meas.net_mwh == meas.measured_only.net_mwh
    assert meas.p50_mwh == meas.measured_only.p50_mwh
    assert meas.p90_mwh == meas.measured_only.p90_mwh


def test_gap_hours_are_not_present(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0]) + hourly(T0 + timedelta(hours=10), [5.0])
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert result.hours_present == 2
    assert result.valid_hours == 2


def test_extrapolate_gross_without_valid_hours() -> None:
    assert extrapolate_gross(0.0, 0) == 0.0
    assert extrapolate_gross(10.0, 4380) == pytest.approx(20.0)


def test_all_invalid_hours(turbine: Turbine) -> None:
    result = compute_yield(hourly(T0, [None, -999]), MAST, turbine, NO_LOSS_SITE)
    assert result.valid_hours == 0
    assert result.gross_mwh == 0.0
    assert result.mean_wind_speed_hub_ms is None
    assert result.bins == ()
    assert all(s.frequency == 0.0 and s.mean_wind_speed_hub_ms is None for s in result.wind_rose)


def test_no_data_raises(turbine: Turbine) -> None:
    with pytest.raises(NoDataError):
        compute_yield([], MAST, turbine, NO_LOSS_SITE)
    with pytest.raises(NoDataError):
        compute_yield([raw(timestamp="bad")], MAST, turbine, NO_LOSS_SITE)


def test_loss_chain_and_p_values(reference_site: SiteParams) -> None:
    figures = energy_figures(1000.0, reference_site, rated_power_mw=2.0)
    steps = [(s.name, s.fraction, s.energy_after_mwh) for s in figures.loss_chain]
    assert [s[0] for s in steps] == ["availability", "electrical", "wake"]
    assert steps[0][2] == pytest.approx(970.0)
    assert steps[1][2] == pytest.approx(950.6)
    assert steps[2][2] == pytest.approx(893.564)
    assert figures.net_mwh == pytest.approx(893.564)
    assert figures.p50_mwh == figures.net_mwh
    assert figures.p90_mwh == pytest.approx(893.564 * (1 - 1.282 * 0.1))
    assert figures.p75_mwh == pytest.approx(893.564 * (1 - 0.674 * 0.1))
    assert figures.p99_mwh == pytest.approx(893.564 * (1 - 2.326 * 0.1))
    assert figures.full_load_hours == pytest.approx(446.782)
    assert figures.capacity_factor == pytest.approx(446.782 / 8760)


def test_flag_counts_cover_all_flags(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0, "5,0", None, -999, -0.1, 50.0, "x"])
    rows.append(raw(timestamp=(T0 + timedelta(hours=7)).isoformat(), wind_speed=36.0, unit="km/h"))
    rows.append(raw(timestamp=(T0 + timedelta(hours=8)).isoformat(), wind_speed=5.0, unit="kn"))
    rows.append(raw(timestamp=(T0 + timedelta(hours=20)).isoformat(), wind_speed=5.0))
    now = T0 + timedelta(hours=9)
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE, now=now)
    assert set(result.flag_counts) == set(QualityFlag)
    assert all(count == 1 for count in result.flag_counts.values())
    assert result.valid_hours == 3


@pytest.mark.parametrize(
    ("speed", "index"), [(0.0, 0), (0.49, 0), (0.5, 1), (1.49, 1), (7.5, 8), (24.99, 25)]
)
def test_bin_index(speed: float, index: int) -> None:
    assert bin_index(speed) == index


@pytest.mark.parametrize(
    ("deg", "index"),
    [(0, 0), (14.9, 0), (15, 1), (344.9, 11), (345, 0), (359, 0), (360, 0), (270, 9), (-10, 0)],
)
def test_sector_index(deg: float, index: int) -> None:
    assert sector_index(deg) == index


def test_bins_and_wind_rose(turbine: Turbine) -> None:
    rows = [
        raw(timestamp="2026-03-01T00:00:00Z", wind_speed=2.0, direction=0),  # hub 4
        raw(timestamp="2026-03-01T01:00:00Z", wind_speed=2.0, direction=350),  # hub 4
        raw(timestamp="2026-03-01T02:00:00Z", wind_speed=5.0, direction=90),  # hub 10
        raw(timestamp="2026-03-01T03:00:00Z", wind_speed=5.0, direction=None),  # no direction
    ]
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert [b.center_ms for b in result.bins] == [float(k) for k in range(11)]
    by_center = {b.center_ms: b for b in result.bins}
    assert by_center[4.0].hours == 2
    assert by_center[4.0].energy_mwh == pytest.approx(0.6)
    assert by_center[4.0].frequency == pytest.approx(0.5)
    assert (by_center[4.0].lower_ms, by_center[4.0].upper_ms) == (3.5, 4.5)
    assert by_center[0.0].lower_ms == 0.0
    assert by_center[10.0].hours == 2
    assert sum(b.hours for b in result.bins) == 4

    rose = result.wind_rose
    assert len(rose) == 12
    assert (rose[0].start_deg, rose[0].end_deg, rose[0].center_deg) == (345.0, 15.0, 0.0)
    assert rose[0].hours == 2
    assert rose[0].frequency == pytest.approx(2 / 3)
    assert rose[0].energy_mwh == pytest.approx(0.6)
    assert rose[0].mean_wind_speed_hub_ms == pytest.approx(4.0)
    assert rose[3].hours == 1
    assert rose[3].energy_mwh == pytest.approx(2.0)
    assert sum(s.hours for s in rose) == 3


def test_monthly_values_are_contiguous_and_utc(turbine: Turbine) -> None:
    rows = [
        raw(timestamp="2026-01-01T00:30:00+01:00", wind_speed=5.0),  # 2025-12-31T23Z
        raw(timestamp="2026-02-15T00:00:00Z", wind_speed=5.0),
        raw(timestamp="2026-02-16T00:00:00Z", wind_speed=2.0),
    ]
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    months = {m.month: m for m in result.monthly}
    assert result.monthly[0].month == "2025-02"
    assert result.monthly[-1].month == "2026-02"
    assert len(result.monthly) == 13
    assert months["2025-12"].gross_measured_mwh == pytest.approx(2.0)
    assert months["2026-01"].valid_hours == 0
    assert months["2026-02"].valid_hours == 2
    assert months["2026-02"].gross_measured_mwh == pytest.approx(2.3)
    assert sum(m.gross_measured_mwh for m in result.monthly) == pytest.approx(
        result.gross_measured_mwh
    )


def test_window_hours_exposed_for_downstream(turbine: Turbine) -> None:
    result = compute_yield(hourly(T0, [5.0, None]), MAST, turbine, NO_LOSS_SITE)
    assert [h.flag for h in result.hours] == [QualityFlag.OK, QualityFlag.MISSING]


def test_stray_future_timestamp_does_not_move_the_window(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0, 6.0, 7.0])
    rows.append(raw(timestamp=(T0 + timedelta(days=30)).isoformat(), wind_speed=8.0))
    now = T0 + timedelta(hours=3)

    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE, now=now)

    assert result.window_end == T0 + timedelta(hours=3)
    assert result.valid_hours == 3
    assert result.future_rows == 1
    assert result.flag_counts[QualityFlag.FUTURE_TIMESTAMP] == 1
    assert any("future" in w for w in result.warnings)
    assert not QualityFlag.FUTURE_TIMESTAMP.is_valid


def test_future_guard_allows_small_clock_skew(turbine: Turbine) -> None:
    rows = hourly(T0, [5.0, 6.0])
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE, now=T0 - timedelta(minutes=30))
    assert result.future_rows == 0
    assert result.valid_hours == 2


def test_coverage_below_threshold_is_flagged(turbine: Turbine) -> None:
    sparse = compute_yield(hourly(T0, [5.0] * 24), MAST, turbine, NO_LOSS_SITE)
    assert sparse.coverage_sufficient is False
    assert any("coverage" in w for w in sparse.warnings)

    full_year = hourly(T0, [5.0] * HOURS_PER_YEAR)
    dense = compute_yield(full_year, MAST, turbine, NO_LOSS_SITE)
    assert dense.coverage_sufficient is True
    assert dense.warnings == ()


@pytest.mark.parametrize("direction", [-999, -1, 361, 400])
def test_out_of_range_direction_is_excluded_from_wind_rose(
    turbine: Turbine, direction: int
) -> None:
    rows = [
        raw(timestamp="2026-03-01T00:00:00Z", wind_speed=5.0, direction=90),
        raw(timestamp="2026-03-01T01:00:00Z", wind_speed=5.0, direction=direction),
    ]
    result = compute_yield(rows, MAST, turbine, NO_LOSS_SITE)
    assert sum(s.hours for s in result.wind_rose) == 1
    assert result.wind_rose[3].hours == 1  # 90 deg sector
    # Energy still counts both hours: direction does not affect yield.
    assert sum(b.hours for b in result.bins) == 2


@pytest.mark.parametrize("direction", [0, 359, 360])
def test_boundary_directions_are_valid(direction: int) -> None:
    assert direction_is_valid(direction)
