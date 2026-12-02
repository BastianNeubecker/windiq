"""Source-agnostic contract and tolerant raw models for measurement data sources.

The raw models mirror the upstream payloads as closely as possible without
interpreting them: wind speeds stay ``float | str | None``, timestamps are kept
as the original string next to a parsed, offset-aware ``datetime``. Unknown
fields are ignored. Mapping to domain types happens elsewhere.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, Self, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

__all__ = [
    "MasterData",
    "MeasurementPage",
    "MeasurementSource",
    "RawLosses",
    "RawMast",
    "RawMeasurement",
    "RawPowerCurvePoint",
    "RawSite",
    "RawTurbine",
    "RejectedRow",
    "SourceAuthError",
    "SourceError",
    "SourceProtocolError",
    "SourceRequestError",
    "SourceUnavailableError",
    "parse_iso_timestamp",
]


# --- Errors -----------------------------------------------------------------


class SourceError(Exception):
    """Base class for all data-source failures."""


class SourceUnavailableError(SourceError):
    """The source could not be reached or kept failing after all retries."""

    def __init__(self, message: str, *, attempts: int, last_status: int | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.last_status = last_status


class SourceAuthError(SourceError):
    """Authentication failed (bad credentials, or token rejected after re-auth)."""


class SourceRequestError(SourceError):
    """The source rejected a request with a non-retryable client error (4xx)."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class SourceProtocolError(SourceError):
    """The source answered, but the payload is not valid JSON or has an unexpected shape."""


# --- Helpers ----------------------------------------------------------------


def parse_iso_timestamp(value: str) -> datetime | None:
    """Parse an ISO 8601 timestamp; return ``None`` if invalid or lacking a UTC offset."""
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


class _RawModel(BaseModel):
    """Base for raw payload models: ignores unknown fields and keeps the original payload."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    source_payload: dict[str, Any] = Field(default_factory=dict, exclude=True, repr=False)

    @model_validator(mode="before")
    @classmethod
    def _keep_payload(cls, data: Any) -> Any:
        if isinstance(data, dict) and "source_payload" not in data:
            return {**data, "source_payload": dict(data)}
        return data


# --- Master data ------------------------------------------------------------


class RawMast(_RawModel):
    """Met mast master data (``GET /v1/mast``). Unversioned upstream."""

    id: str
    name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    measurement_height_m: float
    operator: str | None = None
    commissioned_at: str | None = None


class RawPowerCurvePoint(BaseModel):
    """One support point of a turbine power curve."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    wind_speed_ms: float
    power_kw: float


class _VersionedRawModel(_RawModel):
    version: int
    updated_at: str
    updated_at_parsed: datetime | None = None

    @model_validator(mode="after")
    def _parse_updated_at(self) -> Self:
        if self.updated_at_parsed is None:
            object.__setattr__(self, "updated_at_parsed", parse_iso_timestamp(self.updated_at))
        return self


class RawTurbine(_VersionedRawModel):
    """Turbine master data incl. power curve (``GET /v1/turbine``)."""

    id: str
    name: str | None = None
    rated_power_kw: float
    hub_height_m: float
    rotor_diameter_m: float | None = None
    cut_in_wind_speed_ms: float
    cut_out_wind_speed_ms: float
    power_curve: list[RawPowerCurvePoint]


class RawLosses(BaseModel):
    """Loss factors as fractions (0.03 = 3 %)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    availability: float
    electrical: float
    wake: float


class RawSite(_VersionedRawModel):
    """Site master data (``GET /v1/site``)."""

    id: str
    name: str | None = None
    mast_id: str
    shear_exponent: float
    losses: RawLosses
    uncertainty: float


@dataclass(frozen=True, slots=True)
class MasterData:
    """Mast, turbine and site fetched together."""

    mast: RawMast
    turbine: RawTurbine
    site: RawSite


# --- Measurements -----------------------------------------------------------


class RawMeasurement(_RawModel):
    """One hourly measurement as delivered, without unit conversion or validation of values.

    ``timestamp_parsed`` keeps the original offset; UTC normalisation is up to the caller.
    A row whose ``timestamp`` cannot be parsed (or has no offset) fails validation.
    """

    timestamp: str
    timestamp_parsed: datetime | None = None
    wind_speed: float | str | None
    unit: str | None = None
    wind_direction_deg: int | None = None
    version: int
    updated_at: str
    updated_at_parsed: datetime | None = None

    @model_validator(mode="after")
    def _parse_timestamps(self) -> Self:
        if self.timestamp_parsed is None:
            parsed = parse_iso_timestamp(self.timestamp)
            if parsed is None:
                msg = "timestamp is not ISO 8601 with a UTC offset"
                raise ValueError(msg)
            object.__setattr__(self, "timestamp_parsed", parsed)
        if self.updated_at_parsed is None:
            object.__setattr__(self, "updated_at_parsed", parse_iso_timestamp(self.updated_at))
        return self


@dataclass(frozen=True, slots=True)
class RejectedRow:
    """A measurement row that could not be parsed, kept for diagnostics."""

    index: int
    reason: str
    payload: Any


@dataclass(frozen=True, slots=True)
class MeasurementPage:
    """One page of measurements. Rows that fail validation land in ``rejected``."""

    data: list[RawMeasurement]
    next_cursor: str | None
    rejected: list[RejectedRow] = field(default_factory=list)

    @classmethod
    def from_payload(cls, payload: Any) -> MeasurementPage:
        """Build a page from decoded JSON; raise ``SourceProtocolError`` on a wrong envelope."""
        if not isinstance(payload, dict):
            msg = f"measurement page must be a JSON object, got {type(payload).__name__}"
            raise SourceProtocolError(msg)
        rows = payload.get("data")
        if not isinstance(rows, list):
            msg = "measurement page has no 'data' list"
            raise SourceProtocolError(msg)
        cursor = payload.get("next_cursor")
        if cursor is not None and not isinstance(cursor, str):
            msg = "measurement page 'next_cursor' must be a string or null"
            raise SourceProtocolError(msg)

        data: list[RawMeasurement] = []
        rejected: list[RejectedRow] = []
        for index, row in enumerate(rows):
            try:
                data.append(RawMeasurement.model_validate(row))
            except ValidationError as exc:
                rejected.append(RejectedRow(index, _summarize(exc), row))
        return cls(data=data, next_cursor=cursor or None, rejected=rejected)


def _summarize(exc: ValidationError) -> str:
    """Compact, input-free description of a validation error."""
    parts = [
        f"{'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
        for err in exc.errors(include_input=False, include_url=False)
    ]
    return "; ".join(parts)


# --- Contract ---------------------------------------------------------------


@runtime_checkable
class MeasurementSource(Protocol):
    """A provider of master data and hourly measurements for one met mast."""

    def fetch_mast(self) -> RawMast:
        """Return the mast master data."""
        ...

    def fetch_turbine(self) -> RawTurbine:
        """Return the turbine master data incl. power curve."""
        ...

    def fetch_site(self) -> RawSite:
        """Return the site master data (shear, losses, uncertainty)."""
        ...

    def fetch_master_data(self) -> MasterData:
        """Return mast, turbine and site together."""
        ...

    def iter_measurement_pages(
        self,
        *,
        since: datetime | None = None,
        updated_since: datetime | None = None,
    ) -> Iterator[MeasurementPage]:
        """Yield measurement pages, filtered by measurement time and/or change time."""
        ...
