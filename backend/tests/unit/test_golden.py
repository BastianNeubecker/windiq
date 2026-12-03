"""Golden test on a small synthetic dataset with hand-computed expectations.

Setup: mast 100 m, hub 400 m, alpha 0.5 -> v_hub = 2 * v_meas exactly.
Curve (3 m/s, 100 kW), (5, 500), (10, 2000); cut-in 3, cut-out 20; rated 2 MW.

Hour (UTC)        raw            flag            v_hub  P [kW]  E [MWh]
2025-01-01 12:00  10.0           outside window (latest - 8760 h, exclusive)
2025-01-01 13:00  4.0            ok              8      1400    1.4
2026-01-01 00:00  2.0            ok              4      300     0.3
2026-01-01 01:00  "2,5"          parsed_string   5      500     0.5
2026-01-01 02:00  18 km/h        converted_unit  10     2000    2.0
2026-01-01 03:00  null           missing
2026-01-01 04:00  -999           sentinel
2026-01-01 05:00  -0.2           negative
2026-01-01 06:00  45.0           implausible
2026-01-01 07:00  5.0 knots      unknown_unit
2026-01-01 08:00  "abc"          unparseable
2026-01-01 09:00  3 rows; v2 with newest updated_at (7.0, "+02:00") wins
                                 ok              14     2000    2.0
2026-01-01 10:00  12.0           ok              24     0 (> cut-out)
2026-01-01 11:00  1.0            ok              2      0 (< cut-in)
2026-01-01 12:00  10.0           ok              20     2000    2.0 (= cut-out)

valid 8, gross_measured 8.2, gross = 8.2 * 8760 / 8 = 8979
net = 8979 * 0.97 * 0.98 * 0.94 = 8023.311156
P90 = net * (1 - 1.282 * 0.1) = 6994.7226658
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from windiq.core import (
    GapPolicy,
    Losses,
    MastInfo,
    QualityFlag,
    RawMeasurement,
    SiteParams,
    compute_yield,
)

from .conftest import make_turbine

DATA = Path(__file__).parent / "data" / "golden_measurements.json"


def load() -> list[RawMeasurement]:
    rows = json.loads(DATA.read_text())
    return [
        RawMeasurement(
            timestamp=r["timestamp"],
            wind_speed=r["wind_speed"],
            unit=r["unit"],
            wind_direction_deg=r["wind_direction_deg"],
            version=r["version"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


def test_golden() -> None:
    turbine = make_turbine(
        ((3.0, 100.0), (5.0, 500.0), (10.0, 2000.0)), rated_kw=2000.0, hub_m=400.0, cut_out=20.0
    )
    site = SiteParams(shear_exponent=0.5, losses=Losses(0.03, 0.02, 0.06), uncertainty=0.10)
    r = compute_yield(load(), MastInfo(100.0), turbine, site, GapPolicy.EXTRAPOLATE)

    assert r.window_start == datetime(2025, 1, 1, 13, tzinfo=UTC)
    assert r.window_end == datetime(2026, 1, 1, 13, tzinfo=UTC)
    assert r.hours_present == 14
    assert r.valid_hours == 8
    assert r.duplicates_resolved == 2
    assert r.rejected_rows == 0
    assert r.coverage == pytest.approx(8 / 8760)
    assert r.gross_measured_mwh == pytest.approx(8.2)
    assert r.gross_extrapolated_mwh == pytest.approx(8979.0)
    assert r.gross_mwh == pytest.approx(8979.0)
    assert r.net_mwh == pytest.approx(8023.311156)
    assert r.p50_mwh == pytest.approx(8023.311156)
    assert r.p90_mwh == pytest.approx(6994.7226658)
    assert r.measured_only.net_mwh == pytest.approx(8.2 * 0.893564)
    assert r.headline.full_load_hours == pytest.approx(8023.311156 / 2.0)

    expected_flags = dict.fromkeys(QualityFlag, 1) | {
        QualityFlag.OK: 6,
        QualityFlag.FUTURE_TIMESTAMP: 0,
    }
    assert dict(r.flag_counts) == expected_flags

    months = {m.month: m for m in r.monthly}
    assert len(r.monthly) == 13
    assert months["2025-01"].gross_measured_mwh == pytest.approx(1.4)
    assert months["2026-01"].gross_measured_mwh == pytest.approx(6.8)
    assert months["2026-01"].valid_hours == 7

    by_bin = {b.center_ms: b.hours for b in r.bins if b.hours}
    assert by_bin == {2.0: 1, 4.0: 1, 5.0: 1, 8.0: 1, 10.0: 1, 14.0: 1, 20.0: 1, 24.0: 1}

    rose = {s.index: (s.hours, round(s.energy_mwh, 9)) for s in r.wind_rose if s.hours}
    assert rose == {0: (2, 0.8), 1: (1, 2.0), 9: (5, 5.4)}
