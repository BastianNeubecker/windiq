import pytest

from windiq.core.uncertainty import Z_P75, Z_P90, Z_P99, exceedance, p90


def test_p90_formula() -> None:
    # P90 = P50 * (1 - 1.282 * U)
    assert p90(1000.0, 0.10) == pytest.approx(1000.0 * (1 - 0.1282))
    assert p90(7558.558230091164, 0.10) == pytest.approx(6589.551064993477)


def test_z_constants() -> None:
    assert (Z_P75, Z_P90, Z_P99) == (0.674, 1.282, 2.326)


def test_zero_uncertainty_returns_p50() -> None:
    assert exceedance(500.0, 0.0, Z_P99) == 500.0


def test_floored_at_zero() -> None:
    assert exceedance(500.0, 0.5, Z_P99) == 0.0


@pytest.mark.parametrize(("p50", "u", "z"), [(-1.0, 0.1, 1.0), (1.0, -0.1, 1.0), (1.0, 0.1, -1.0)])
def test_rejects_negative_inputs(p50: float, u: float, z: float) -> None:
    with pytest.raises(ValueError, match=">= 0"):
        exceedance(p50, u, z)
