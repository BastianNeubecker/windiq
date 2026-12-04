"""Check against the full API snapshot (not committed). Skips when the file is absent."""

import json
from pathlib import Path

import pytest

from windiq.core import MastInfo, RawMeasurement, SiteParams, Turbine, compute_yield

SNAPSHOT = Path(__file__).resolve().parents[3] / ".planning" / "rows.json"


@pytest.mark.skipif(not SNAPSHOT.exists(), reason="local snapshot .planning/rows.json missing")
def test_full_year_snapshot(
    reference_mast: MastInfo, reference_turbine: Turbine, reference_site: SiteParams
) -> None:
    rows = [
        RawMeasurement(
            timestamp=r["timestamp"],
            wind_speed=r["wind_speed"],
            unit=r["unit"],
            wind_direction_deg=r["wind_direction_deg"],
            version=r["version"],
            updated_at=r["updated_at"],
        )
        for r in json.loads(SNAPSHOT.read_text())
    ]
    r = compute_yield(rows, reference_mast, reference_turbine, reference_site)
    assert r.valid_hours == 8587
    assert round(r.coverage * 100, 1) == 98.0
    assert r.gross_measured_mwh == pytest.approx(8292, abs=1)
    assert r.gross_extrapolated_mwh == pytest.approx(8459, abs=1)
    assert r.extrapolated.net_mwh == pytest.approx(7559, abs=1)
    assert r.extrapolated.p90_mwh == pytest.approx(6590, abs=1)
    # Default policy fill: 101 h interpolated, 72 h (the April outage) month-filled.
    assert r.gap_fill.interpolated_hours == 101
    assert r.gap_fill.month_filled_hours == 72
    assert r.gap_fill.fallback_hours == 0
    assert r.gross_mwh == pytest.approx(8444, abs=1)
    assert r.net_mwh == pytest.approx(7546, abs=1)
    assert r.p90_mwh == pytest.approx(6578, abs=1)
    assert r.duplicates_resolved == 20
