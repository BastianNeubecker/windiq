import pytest

from windiq.core.shear import shear_factor, to_hub_height


def test_power_law() -> None:
    assert to_hub_height(5.0, 100.0, 140.0, 0.2) == pytest.approx(5.0 * 1.4**0.2)
    assert to_hub_height(5.0, 100.0, 400.0, 0.5) == pytest.approx(10.0)


def test_same_height_or_zero_alpha_is_identity() -> None:
    assert shear_factor(100.0, 100.0, 0.3) == 1.0
    assert shear_factor(100.0, 140.0, 0.0) == 1.0


@pytest.mark.parametrize(("meas", "hub"), [(0.0, 140.0), (100.0, 0.0), (-1.0, 140.0)])
def test_rejects_non_positive_heights(meas: float, hub: float) -> None:
    with pytest.raises(ValueError, match="heights"):
        shear_factor(meas, hub, 0.2)
