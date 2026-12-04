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

Policy fill on the same data: no gap run of <= 3 h between two valid hours (03:00-08:00 is
6 h), and no calendar month has 168 valid hours, so all 8752 gap hours fall back to the
annual mean 8.2 / 8 = 1.025 MWh: gross 8.2 + 8752 * 1.025 = 8979, identical to extrapolate.
``test_golden_fill`` below covers interpolation and month filling with a full year.
"""

import json
from datetime import UTC, datetime, timedelta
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
    filled = compute_yield(load(), MastInfo(100.0), turbine, site)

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

    assert filled.gap_policy is GapPolicy.FILL
    assert filled.gap_fill.interpolated_hours == 0
    assert filled.gap_fill.month_filled_hours == 8752
    assert filled.gap_fill.fallback_hours == 8752
    assert filled.gross_filled_mwh == pytest.approx(8979.0)
    assert filled.p50_mwh == pytest.approx(8023.311156)
    assert filled.p90_mwh == pytest.approx(6994.7226658)


def test_golden_fill() -> None:
    """Calendar year 2026 (window = 8760 h), same turbine, hub = 2 x measured speed.

    Month     data                                               E per hour [MWh]
    Jan       5.0 m/s (hub 10, 2.0 MWh); 10 Jan 09:00 2.0 m/s (hub 4, 0.3),
              10:00-12:00 not delivered, 13:00 4.0 m/s (hub 8, 1.4)
              -> 3 h interpolated at hub 5, 6, 7: 0.5 + 0.8 + 1.1 = 2.4
    Feb       first 100 h (to 5 Feb 03:00) at 5.0 m/s, remaining 572 h not delivered
              -> pool 100 h < 168: fallback to the annual mean
    Apr       2.5 m/s (hub 5, 0.5 MWh); 10-12 Apr (72 h) not delivered
              -> month fill 72 * 0.5 = 36
    Jun       15 Jun 10:00-13:00 null (4 h, too long to interpolate)
              -> month fill 4 * 2.0 = 8
    Dec       31 Dec 22:00 and 23:00 null (window end, no right neighbour)
              -> month fill 2 * 2.0 = 4
    others    5.0 m/s, 2.0 MWh

    valid = 8760 - 3 - 572 - 72 - 4 - 2 = 8107
    measured = 739 * 2 + 0.3 + 1.4 + 100 * 2 + 648 * 0.5 + (8107 - 741 - 100 - 648) * 2
             = 15239.7
    fallback = 572 * 15239.7 / 8107
    fill gross = 15239.7 + 2.4 + 36 + 8 + 4 + fallback
    extrapolated gross = 15239.7 * 8760 / 8107
    """
    turbine = make_turbine(
        ((3.0, 100.0), (5.0, 500.0), (10.0, 2000.0)), rated_kw=2000.0, hub_m=400.0, cut_out=20.0
    )
    site = SiteParams(shear_exponent=0.5, losses=Losses(0.03, 0.02, 0.06), uncertainty=0.10)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    special = {
        datetime(2026, 1, 10, 9, tzinfo=UTC): 2.0,
        datetime(2026, 1, 10, 13, tzinfo=UTC): 4.0,
    }
    absent = {datetime(2026, 1, 10, h, tzinfo=UTC) for h in (10, 11, 12)}
    null = {datetime(2026, 6, 15, h, tzinfo=UTC) for h in (10, 11, 12, 13)} | {
        datetime(2026, 12, 31, h, tzinfo=UTC) for h in (22, 23)
    }
    rows = []
    for i in range(8760):
        h = start + timedelta(hours=i)
        if h in absent or (h.month == 2 and h >= datetime(2026, 2, 5, 4, tzinfo=UTC)):
            continue
        if h.month == 4 and h.day in (10, 11, 12):
            continue
        speed = None if h in null else special.get(h, 2.5 if h.month == 4 else 5.0)
        rows.append(
            RawMeasurement(
                timestamp=h.isoformat(),
                wind_speed=speed,
                unit="m/s",
                wind_direction_deg=270,
                version=1,
                updated_at=h.isoformat(),
            )
        )

    r = compute_yield(rows, MastInfo(100.0), turbine, site)

    measured = 15239.7
    fallback = 572 * measured / 8107
    gross = measured + 2.4 + 36 + 8 + 4 + fallback
    net = gross * 0.97 * 0.98 * 0.94
    assert r.valid_hours == 8107
    assert r.gross_measured_mwh == pytest.approx(measured)
    assert r.gross_extrapolated_mwh == pytest.approx(measured * 8760 / 8107)
    g = r.gap_fill
    assert g.interpolated_hours == 3
    assert g.interpolated_mwh == pytest.approx(2.4)
    assert g.month_filled_hours == 72 + 4 + 2 + 572
    assert g.fallback_hours == 572
    assert g.fallback_mwh == pytest.approx(fallback)
    assert g.month_filled_mwh == pytest.approx(36 + 8 + 4 + fallback)
    assert r.gross_filled_mwh == pytest.approx(gross)
    assert r.p50_mwh == pytest.approx(net)
    assert r.p90_mwh == pytest.approx(net * (1 - 1.282 * 0.1))
    months = {m.month: (m.filled_hours, round(m.filled_mwh, 6)) for m in r.monthly}
    assert {k: v for k, v in months.items() if v[0]} == {
        "2026-01": (3, 2.4),
        "2026-02": (572, round(fallback, 6)),
        "2026-04": (72, 36.0),
        "2026-06": (4, 8.0),
        "2026-12": (2, 4.0),
    }
