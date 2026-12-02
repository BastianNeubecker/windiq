import pytest

from windiq.core.units import SpeedUnit, kmh_to_ms, ms_to_kmh, parse_unit, to_ms


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("m/s", SpeedUnit.METERS_PER_SECOND),
        ("km/h", SpeedUnit.KILOMETERS_PER_HOUR),
        (" KM/H ", SpeedUnit.KILOMETERS_PER_HOUR),
        ("M/S", SpeedUnit.METERS_PER_SECOND),
        ("kn", None),
        ("mph", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_unit(label: str | None, expected: SpeedUnit | None) -> None:
    assert parse_unit(label) is expected


def test_kmh_conversion() -> None:
    assert kmh_to_ms(36.0) == pytest.approx(10.0)
    assert ms_to_kmh(10.0) == pytest.approx(36.0)
    assert to_ms(18.0, SpeedUnit.KILOMETERS_PER_HOUR) == pytest.approx(5.0)
    assert to_ms(18.0, SpeedUnit.METERS_PER_SECOND) == 18.0
