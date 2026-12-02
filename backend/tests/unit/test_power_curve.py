import pytest

from windiq.core.models import Turbine
from windiq.core.power_curve import power_kw

from .conftest import make_turbine


@pytest.mark.parametrize(
    ("speed", "expected"),
    [
        (0.0, 0.0),
        (2.99, 0.0),  # below cut-in
        (3.0, 55.0),  # cut-in itself is operating
        (3.5, 117.5),  # interpolation 55..180
        (7.0, 1053.0),  # exactly on a support point
        (7.25, 1053.0 + 0.25 * (1550.0 - 1053.0)),
        (14.0, 3600.0),
        (25.0, 3600.0),  # cut-out itself is operating
        (25.01, 0.0),  # above cut-out
        (40.0, 0.0),
    ],
)
def test_reference_curve(reference_turbine: Turbine, speed: float, expected: float) -> None:
    assert power_kw(speed, reference_turbine) == pytest.approx(expected)


def test_above_last_point_until_cut_out_returns_last_value() -> None:
    turbine = make_turbine(((3.0, 100.0), (10.0, 2000.0)), rated_kw=2000.0, cut_out=20.0)
    assert power_kw(15.0, turbine) == 2000.0
    assert power_kw(20.0, turbine) == 2000.0
    assert power_kw(20.5, turbine) == 0.0


def test_below_first_point_above_cut_in_is_zero() -> None:
    turbine = make_turbine(((4.0, 100.0), (10.0, 2000.0)), rated_kw=2000.0, cut_in=3.0)
    assert power_kw(3.5, turbine) == 0.0
    assert power_kw(4.0, turbine) == 100.0


def test_curve_is_sorted_on_construction() -> None:
    turbine = make_turbine(((10.0, 2000.0), (3.0, 0.0), (5.0, 500.0)), rated_kw=2000.0)
    assert [p.wind_speed_ms for p in turbine.power_curve] == [3.0, 5.0, 10.0]
    assert power_kw(4.0, turbine) == pytest.approx(250.0)
