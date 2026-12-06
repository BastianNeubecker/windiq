"""In-memory ``MeasurementSource`` and payload builders for ingest/calc/API tests."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ValidationError

from windiq.sources import (
    MasterData,
    MeasurementPage,
    RawMast,
    RawMeasurement,
    RawSite,
    RawTurbine,
    RejectedRow,
    RequestStats,
    SourceProtocolError,
    SourceUnavailableError,
)

START = datetime(2026, 1, 1, tzinfo=UTC)
CURVE_KW = [0, 0, 0, 55, 180, 385, 680, 1053, 1550, 2126, 2780, 3250, 3520, 3590, *([3600] * 12)]


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def mast_payload() -> dict[str, Any]:
    return {
        "id": "MM-1",
        "name": "Test mast",
        "latitude": 51.0,
        "longitude": 14.0,
        "measurement_height_m": 100,
        "operator": "test",
        "commissioned_at": "2023-04-01",
    }


def turbine_payload(version: int = 49, rated_kw: float = 3600) -> dict[str, Any]:
    return {
        "id": "T-1",
        "name": "Test turbine",
        "rated_power_kw": rated_kw,
        "hub_height_m": 140,
        "rotor_diameter_m": 136,
        "cut_in_wind_speed_ms": 3,
        "cut_out_wind_speed_ms": 25,
        "power_curve": [
            {"wind_speed_ms": float(i), "power_kw": float(min(p, rated_kw))}
            for i, p in enumerate(CURVE_KW)
        ],
        "version": version,
        "updated_at": iso(START + timedelta(days=version)),
    }


def site_payload(version: int = 49, wake: float = 0.06) -> dict[str, Any]:
    return {
        "id": "S-1",
        "name": "Test site",
        "mast_id": "MM-1",
        "shear_exponent": 0.2,
        "losses": {"availability": 0.03, "electrical": 0.02, "wake": wake},
        "uncertainty": 0.1,
        "version": version,
        "updated_at": iso(START + timedelta(days=version)),
    }


def row(
    hour: int,
    speed: float | str | None = 8.0,
    *,
    version: int = 1,
    unit: str = "m/s",
    direction: int = 200,
    updated_at: datetime | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """One measurement row for hour ``hour`` after ``START``."""
    moment = START + timedelta(hours=hour)
    return {
        "timestamp": timestamp or iso(moment),
        "wind_speed": speed,
        "unit": unit,
        "wind_direction_deg": direction,
        "version": version,
        "updated_at": iso(updated_at or moment + timedelta(minutes=5)),
    }


def rows(hours: int, start_hour: int = 0) -> list[dict[str, Any]]:
    """Hourly rows with a deterministic speed pattern between 4 and 12 m/s."""
    return [row(h, 4.0 + (h * 7 % 9)) for h in range(start_hour, start_hour + hours)]


@dataclass
class FakeSource:
    """Serves mutable payloads; can fail after a number of pages.

    Pages are cut with an offset cursor that is re-applied to the *current* data for
    every page, like the real API. ``after_page(number, source)`` runs between pages
    and may mutate ``measurements`` to make rows shift between pages.
    """

    measurements: list[dict[str, Any]] = field(default_factory=list)
    mast: dict[str, Any] = field(default_factory=mast_payload)
    turbine: dict[str, Any] = field(default_factory=turbine_payload)
    site: dict[str, Any] = field(default_factory=site_payload)
    page_size: int = 25
    fail_after_pages: int | None = None
    rejected_per_page: int = 0
    calls: list[dict[str, datetime | None]] = field(default_factory=list)
    stats: RequestStats = field(default_factory=RequestStats)
    after_page: Callable[[int, FakeSource], None] | None = None

    def _master[M: BaseModel](self, model: type[M], payload: dict[str, Any]) -> M:
        # Like WindIQApiClient: a payload the model rejects is a protocol error.
        self.stats.requests += 1
        try:
            return model.model_validate(copy.deepcopy(payload))
        except ValidationError as exc:
            raise SourceProtocolError(f"unexpected payload shape: {exc.error_count()}") from None

    def fetch_mast(self) -> RawMast:
        return self._master(RawMast, self.mast)

    def fetch_turbine(self) -> RawTurbine:
        return self._master(RawTurbine, self.turbine)

    def fetch_site(self) -> RawSite:
        return self._master(RawSite, self.site)

    def fetch_master_data(self) -> MasterData:
        return MasterData(self.fetch_mast(), self.fetch_turbine(), self.fetch_site())

    def _parse(self) -> MeasurementPage:
        """All rows through the real page parser: invalid rows land in ``rejected``."""
        return MeasurementPage.from_payload({"data": copy.deepcopy(self.measurements)})

    def _visible(self, updated_since: datetime | None) -> list[RawMeasurement]:
        parsed = self._parse().data
        if updated_since is not None:
            parsed = [
                r
                for r in parsed
                if r.updated_at_parsed is not None and r.updated_at_parsed >= updated_since
            ]
            parsed.sort(key=lambda r: r.updated_at_parsed or START)
        return parsed

    def iter_measurement_pages(
        self, *, since: datetime | None = None, updated_since: datetime | None = None
    ) -> Iterator[MeasurementPage]:
        self.calls.append({"since": since, "updated_since": updated_since})
        offset = 0
        number = 0
        while True:
            number += 1
            if self.fail_after_pages is not None and number > self.fail_after_pages:
                self.stats.errors_by_kind["503"] += 1
                raise SourceUnavailableError("GET /v1/measurements failed", attempts=6)
            parsed = self._visible(updated_since)
            chunk = parsed[offset : offset + self.page_size]
            more = offset + self.page_size < len(parsed)
            rejected = [
                RejectedRow(i, "timestamp: invalid", {"timestamp": "garbage"})
                for i in range(self.rejected_per_page)
            ]
            if number == 1:
                rejected += self._parse().rejected
            self.stats.requests += 1
            yield MeasurementPage(
                data=chunk, next_cursor=str(number) if more else None, rejected=rejected
            )
            if not more:
                return
            offset += self.page_size
            if self.after_page is not None:
                self.after_page(number, self)

    def reset_stats(self) -> RequestStats:
        previous, self.stats = self.stats, RequestStats()
        return previous
