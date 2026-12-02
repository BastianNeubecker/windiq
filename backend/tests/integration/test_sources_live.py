"""Opt-in smoke test against the real WindIQ API (``WINDIQ_LIVE=1`` or ``-m live``)."""

from __future__ import annotations

import pytest

from windiq.config import Settings
from windiq.sources import WindIQApiClient

pytestmark = pytest.mark.live


def test_live_auth_and_first_page() -> None:
    settings = Settings()
    with WindIQApiClient.from_settings(settings, page_size=50) as client:
        master = client.fetch_master_data()
        first_page = next(client.iter_measurement_pages())

    assert master.mast.measurement_height_m > 0
    assert master.turbine.power_curve
    assert first_page.data
    assert first_page.data[0].timestamp_parsed is not None
    stats = client.stats.snapshot()
    print(  # counts only, no secrets
        f"live: rows={len(first_page.data)} rejected={len(first_page.rejected)} "
        f"turbine_v={master.turbine.version} site_v={master.site.version} "
        f"next_cursor={'yes' if first_page.next_cursor else 'no'} stats={stats}"
    )
