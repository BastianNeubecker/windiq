import math
from datetime import UTC, datetime

import pytest

from windiq.core.models import (
    CleanHour,
    InvalidInputError,
    Losses,
    MastInfo,
    QualityFlag,
    SiteParams,
)

from .conftest import make_turbine

CURVE = ((3.0, 0.0), (10.0, 2000.0))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"rated_kw": 0.0},
        {"rated_kw": math.inf},
        {"hub_m": 0.0},
        {"cut_in": -1.0},
        {"cut_in": 25.0, "cut_out": 25.0},
        {"cut_out": math.nan},
    ],
)
def test_turbine_rejects_invalid_params(kwargs: dict[str, float]) -> None:
    with pytest.raises(InvalidInputError):
        make_turbine(CURVE, **kwargs)


@pytest.mark.parametrize(
    "curve",
    [
        ((3.0, 0.0),),
        ((3.0, 0.0), (3.0, 10.0)),
        ((3.0, -1.0), (10.0, 2000.0)),
        ((-1.0, 0.0), (10.0, 2000.0)),
        ((3.0, 0.0), (10.0, math.nan)),
    ],
)
def test_turbine_rejects_invalid_curve(curve: tuple[tuple[float, float], ...]) -> None:
    with pytest.raises(InvalidInputError):
        make_turbine(curve)


def test_rated_power_mw() -> None:
    assert make_turbine(CURVE, rated_kw=3600.0).rated_power_mw == 3.6


@pytest.mark.parametrize("height", [0.0, -5.0, math.inf])
def test_mast_rejects_invalid_height(height: float) -> None:
    with pytest.raises(InvalidInputError):
        MastInfo(measurement_height_m=height)


@pytest.mark.parametrize("value", [-0.01, 1.0, math.nan])
def test_losses_must_be_fractions(value: float) -> None:
    with pytest.raises(InvalidInputError):
        Losses(availability=value, electrical=0.0, wake=0.0)


def test_site_validation() -> None:
    losses = Losses(0.0, 0.0, 0.0)
    with pytest.raises(InvalidInputError):
        SiteParams(shear_exponent=math.nan, losses=losses, uncertainty=0.1)
    with pytest.raises(InvalidInputError):
        SiteParams(shear_exponent=0.2, losses=losses, uncertainty=1.0)


def test_valid_flags() -> None:
    valid = {f for f in QualityFlag if f.is_valid}
    assert valid == {QualityFlag.OK, QualityFlag.CONVERTED_UNIT, QualityFlag.PARSED_STRING}


def test_clean_hour_validity() -> None:
    hour = CleanHour(datetime(2026, 1, 1, tzinfo=UTC), None, 0, QualityFlag.MISSING, 1, None, "m/s")
    assert not hour.is_valid
