"""Response models of the public HTTP API. Energies in MWh, speeds in m/s, fractions 0..1."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


# --- shared -------------------------------------------------------------------


class MasterVersion(_Model):
    """Master data version a calculation was based on."""

    external_id: str
    version: int = Field(description="Upstream version (mast: local counter of payload changes)")


class CalculationMeta(_Model):
    """Provenance and freshness of the served calculation."""

    calculation_id: int
    computed_at: datetime
    cause: str = Field(description="Why this snapshot was computed, e.g. 'revised_measurements'")
    window_start: datetime = Field(description="First hour of the 8760 h window (inclusive)")
    window_end: datetime = Field(description="End of the window (exclusive)")
    gap_policy: Literal["fill", "extrapolate", "measured_only"] = Field(
        description="Gap policy of the headline: fill (interpolation of short gaps plus "
        "calendar-month means), extrapolate (scale to 8760 h) or measured_only"
    )
    master_versions: dict[str, MasterVersion]
    stale: bool = Field(
        description="True if the source could not be synced recently; the values are the "
        "last good calculation"
    )
    stale_since: datetime | None = Field(description="Since when the data is stale")


class LossStep(_Model):
    name: str
    fraction: float
    energy_after_mwh: float


class EnergyFigures(_Model):
    """Gross-to-net chain and exceedance values for one gap policy."""

    gross_mwh: float
    loss_chain: list[LossStep]
    net_mwh: float
    p50_mwh: float
    p75_mwh: float = Field(description="Extra: P75 with z = 0.674")
    p90_mwh: float
    p99_mwh: float = Field(description="Extra: P99 with z = 2.326")
    full_load_hours: float
    capacity_factor: float


class MonthPool(_Model):
    """Valid hours of one calendar month pooled across all years in the window."""

    calendar_month: int = Field(ge=1, le=12)
    valid_hours: int
    mean_energy_mwh: float | None = Field(description="Mean gross energy per valid hour")
    fallback: bool = Field(
        description="True if the pool has too few valid hours and the annual mean was used"
    )


class GapFill(_Model):
    """How the fill policy closed the gaps. Hours are gap hours of the window.

    month_filled_* include the fallback_* hours (annual mean instead of the month mean).
    """

    interpolated_hours: int = Field(description="Hours in runs of <= 3 h, interpolated")
    interpolated_mwh: float
    month_filled_hours: int = Field(description="Hours filled with the calendar-month mean")
    month_filled_mwh: float
    fallback_hours: int = Field(description="Month-filled hours that used the annual mean")
    fallback_mwh: float
    annual_mean_energy_mwh: float | None = Field(description="Mean gross energy per valid hour")
    month_pools: list[MonthPool]


class Losses(_Model):
    availability: float
    electrical: float
    wake: float


# --- /yield -----------------------------------------------------------------


class YieldResponse(CalculationMeta):
    """Current annual energy yield."""

    p50_mwh: float = Field(description="Headline P50 (net) for the configured gap policy")
    p90_mwh: float = Field(description="Headline P90 for the configured gap policy")
    headline: EnergyFigures
    measured_only: EnergyFigures = Field(description="Figures using measured hours only")
    extrapolated: EnergyFigures = Field(description="Figures scaled to 8760 h")
    filled: EnergyFigures | None = Field(
        default=None,
        description="Figures with gaps filled (short-gap interpolation, calendar-month "
        "means); None for snapshots computed before calc version 2",
    )
    gross_measured_mwh: float
    gross_extrapolated_mwh: float
    gross_filled_mwh: float | None = Field(
        default=None, description="Measured plus filled gross energy (policy fill)"
    )
    gap_fill: GapFill | None = Field(
        default=None, description="Breakdown of the gap filling; None before calc version 2"
    )
    hours_in_window: int
    hours_present: int
    valid_hours: int
    coverage: float = Field(description="valid_hours / 8760")
    coverage_sufficient: bool = Field(
        default=True,
        description="False when coverage is below MIN_COVERAGE_FOR_EXTRAPOLATION (0.9): "
        "the figure filled up to a full year is then not representative",
    )
    warnings: list[str] = Field(
        default_factory=list, description="Caveats about this calculation's inputs"
    )
    future_rows: int = Field(
        default=0, description="Rows ignored because their timestamp is > 2 h in the future"
    )
    mean_wind_speed_measured_ms: float | None
    mean_wind_speed_hub_ms: float | None
    shear_exponent: float
    measurement_height_m: float
    hub_height_m: float
    rated_power_kw: float
    losses: Losses
    uncertainty: float = Field(description="Total uncertainty (1 sigma) as a fraction of P50")
    delta_p50_mwh: float | None = Field(description="Change of P50 vs. the previous snapshot")
    delta_p90_mwh: float | None
    previous_calculation_id: int | None


class MonthlyYield(_Model):
    month: str = Field(description="UTC calendar month, YYYY-MM")
    valid_hours: int
    gross_measured_mwh: float
    filled_hours: int | None = Field(
        default=None,
        description="Gap hours of this month (policy fill); None before calc version 2",
    )
    filled_mwh: float | None = Field(
        default=None,
        description="Gross energy assigned to the gap hours of this month (policy fill)",
    )


class MonthlyResponse(CalculationMeta):
    """Gross measured energy per calendar month inside the window, plus the filled share."""

    months: list[MonthlyYield]


class PowerCurvePoint(_Model):
    wind_speed_ms: float
    power_kw: float


class WindSpeedBin(_Model):
    """Hub-height speed bin [lower, upper)."""

    center_ms: float
    lower_ms: float
    upper_ms: float
    hours: int
    frequency: float
    energy_mwh: float


class PowerCurveResponse(CalculationMeta):
    """Turbine power curve plus hub-height speed distribution and energy per bin."""

    rated_power_kw: float
    hub_height_m: float
    cut_in_ms: float
    cut_out_ms: float
    curve: list[PowerCurvePoint]
    bins: list[WindSpeedBin]


class DirectionSector(_Model):
    """Sector [start_deg, end_deg), sector 0 centred on north."""

    index: int
    center_deg: float
    start_deg: float
    end_deg: float
    hours: int
    frequency: float
    energy_mwh: float
    mean_wind_speed_hub_ms: float | None


class WindRoseResponse(CalculationMeta):
    """Frequency and energy per 30 degree direction sector."""

    sectors: list[DirectionSector]


# --- /quality ---------------------------------------------------------------


class QualityDay(_Model):
    """One calendar day (UTC) of the window, for a calendar heat map."""

    date: date
    expected_hours: int = Field(description="Hours of this day inside the window")
    valid: int
    invalid: int = Field(description="Present but rejected by a quality check")
    missing: int = Field(description="No measurement delivered")
    corrected: int = Field(description="Hours whose current value is a revision (version > 1)")


class QualityFunnel(_Model):
    """From expected hours to hours used in the calculation."""

    hours_in_window: int
    hours_present: int
    hours_missing: int
    duplicates_resolved: int = Field(
        description="Hours delivered under several timestamp strings (e.g. Z and +02:00)"
    )
    invalid_hours: int
    valid_hours: int


class QualityResponse(CalculationMeta):
    """Data quality of the window used by the current calculation."""

    flag_counts: dict[str, int]
    valid_flags: list[str]
    funnel: QualityFunnel
    days: list[QualityDay]


# --- /history, /changelog -----------------------------------------------------


class HistoryPoint(_Model):
    calculation_id: int
    computed_at: datetime
    p50_mwh: float
    p90_mwh: float
    gross_mwh: float
    net_mwh: float
    coverage: float


class HistoryResponse(_Model):
    """P50/P90 over all snapshots, oldest first."""

    points: list[HistoryPoint]


class ChangelogEntry(_Model):
    calculation_id: int
    computed_at: datetime
    cause: str
    causes: list[str]
    details: dict[str, Any]
    p50_mwh: float
    p90_mwh: float
    delta_p50_mwh: float | None
    delta_p90_mwh: float | None
    previous_calculation_id: int | None
    master_versions: dict[str, MasterVersion]


class ChangelogResponse(_Model):
    """Snapshots with cause and delta, newest first."""

    entries: list[ChangelogEntry]


# --- /measurements ----------------------------------------------------------


class HourlyMeasurement(_Model):
    ts_utc: datetime = Field(description="Start of the measurement hour (UTC)")
    wind_speed_ms: float | None = Field(description="Cleaned speed at measurement height")
    wind_direction_deg: int | None
    quality_flag: str
    valid: bool
    version: int


class MeasurementsResponse(_Model):
    """Cleaned hourly values, oldest first."""

    from_: datetime = Field(alias="from", serialization_alias="from")
    to: datetime
    count: int
    items: list[HourlyMeasurement]

    model_config = ConfigDict(populate_by_name=True)


# --- /status ----------------------------------------------------------------

_VERSION_DESCRIPTION = (
    "Deployed release: the full git commit SHA of the running image, or `dev` outside production"
)


class RunSummary(_Model):
    """One worker cycle (ingest sync plus calculation step)."""

    id: int
    started_at: datetime
    finished_at: datetime | None = Field(description="None while the cycle is running")
    duration_s: float | None = Field(
        default=None, description="finished_at - started_at in seconds; None while running"
    )
    status: str = Field(description="running | ok | partial (rows rejected) | failed")
    trigger: str | None = Field(
        default=None, description="What started the cycle, e.g. worker, initial, reconcile"
    )
    sync_mode: str | None = Field(description="incremental | full; None if not determined")
    rows_seen: int
    rows_new: int
    rows_revised: int
    rows_rejected: int
    http_requests: int = Field(description="HTTP attempts against the source, incl. retries")
    http_errors: int
    retries: int
    calculation_status: str | None = Field(
        description="Outcome of the calculation step; None if it did not run (yet)"
    )
    error_message: str | None = Field(
        description="Sync error, truncated, with secrets, tokens and URL passwords masked"
    )
    calculation_error: str | None = Field(
        description="Calculation error, truncated, with secrets masked"
    )


class RunsSummary24h(_Model):
    """Totals over finished cycles started in the last 24 h (same basis as ``/status``)."""

    runs: int
    failed: int = Field(description="Cycles whose sync or calculation step failed")
    http_requests: int
    http_errors: int
    retries: int
    new_calculations: int = Field(description="Yield snapshots computed in the last 24 h")


class RunsResponse(_Model):
    """Most recent worker cycles, newest first, plus 24 h totals."""

    items: list[RunSummary]
    summary_24h: RunsSummary24h


class StatusThresholds(_Model):
    measurement_age_degraded_s: float
    consecutive_failures_degraded: int
    no_success_down_s: float
    stale_after_s: float
    min_coverage_for_extrapolation: float


class StatusResponse(_Model):
    """Overall service state with reasons and the numbers behind it."""

    status: Literal["ok", "degraded", "down"]
    reasons: list[str]
    checked_at: datetime
    database: Literal["ok", "unavailable"]
    last_run: RunSummary | None = None
    last_successful_run_at: datetime | None = None
    consecutive_failures: int = 0
    newest_measurement_at: datetime | None = None
    newest_measurement_age_s: float | None = None
    runs_24h: int = 0
    failed_runs_24h: int = 0
    http_requests_24h: int = 0
    error_rate_24h: float | None = Field(
        default=None, description="Failed HTTP attempts / all attempts (incl. retried ones)"
    )
    retries_24h: int = 0
    calculation_id: int | None = None
    calculation_computed_at: datetime | None = None
    calculation_age_s: float | None = None
    stale: bool = False
    stale_since: datetime | None = None
    thresholds: StatusThresholds
    version: str = Field(description=_VERSION_DESCRIPTION)


class Liveness(_Model):
    status: Literal["ok"] = "ok"
    version: str = Field(description=_VERSION_DESCRIPTION)


class Readiness(_Model):
    status: Literal["ready", "unavailable"]
    database: Literal["ok", "unavailable"]
