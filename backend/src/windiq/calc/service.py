"""Build core inputs from the database, compute the yield and store snapshots.

A snapshot is written only when the input hash changes. The hash covers the content of
every current measurement in the window (version, raw value, unit, direction), the
master data versions, the gap policy and ``CALC_VERSION``. Each snapshot records why it
was computed (``cause``) and its delta to the previous snapshot.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from windiq.core import (
    GapPolicy,
    Losses,
    MastInfo,
    PowerCurvePoint,
    SiteParams,
    Turbine,
    YieldResult,
    aggregate,
    clean,
)
from windiq.core.aep import window_bounds
from windiq.core.models import QualityFlag
from windiq.db.models import Calculation, MasterDataSnapshot, Measurement, MeasurementRevision
from windiq.ingest.service import core_measurement, current_master_snapshot
from windiq.sources.base import RawMast, RawSite, RawTurbine

__all__ = [
    "CALC_VERSION",
    "MASTER_ENTITIES",
    "CalcOutcome",
    "MasterSnapshots",
    "MissingMasterDataError",
    "domain_inputs",
    "latest_master_snapshots",
    "result_to_json",
    "run_calculation",
]

_log = structlog.get_logger(__name__)

CALC_VERSION = 2
"""Calculation method version, part of the input hash. Bump when the calculation logic
changes so that a new snapshot is forced (cause ``method_changed``).

1: gap policies measured_only / extrapolate.
2: gap policy fill (short-gap interpolation, calendar-month means) added and made default.
"""

MASTER_ENTITIES = ("mast", "turbine", "site")

_FUTURE = QualityFlag.FUTURE_TIMESTAMP.value
_MAX_FUTURE_ROWS = 1000


class MissingMasterDataError(RuntimeError):
    """No master data snapshot exists yet for an entity."""


@dataclass(frozen=True, slots=True)
class MasterSnapshots:
    """The latest snapshot per master data entity."""

    mast: MasterDataSnapshot
    turbine: MasterDataSnapshot
    site: MasterDataSnapshot

    def versions(self) -> dict[str, dict[str, Any]]:
        """Version info per entity as stored in ``calculation.master_versions``."""
        return {
            name: {
                "snapshot_id": snap.id,
                "external_id": snap.external_id,
                "version": snap.version,
                "content_hash": snap.content_hash,
            }
            for name, snap in (("mast", self.mast), ("turbine", self.turbine), ("site", self.site))
        }


@dataclass(frozen=True, slots=True)
class CalcOutcome:
    """Result of one calculation attempt."""

    status: str  # created | unchanged | skipped
    calculation_id: int | None
    cause: str | None = None
    reason: str | None = None


def latest_master_snapshots(session: Session) -> MasterSnapshots:
    """Return the snapshot of each entity the source serves now; raise if one is missing.

    "Now" means most recently seen, not highest version: after an upstream rollback
    the calculation follows the rolled-back version.
    """
    found: dict[str, MasterDataSnapshot] = {}
    for entity in MASTER_ENTITIES:
        snap = current_master_snapshot(session, entity)
        if snap is None:
            raise MissingMasterDataError(f"no master data snapshot for {entity}")
        found[entity] = snap
    return MasterSnapshots(**found)


def domain_inputs(master: MasterSnapshots) -> tuple[MastInfo, Turbine, SiteParams]:
    """Map stored master data payloads to core domain types (validated by the core)."""
    mast = RawMast.model_validate(master.mast.payload)
    turbine = RawTurbine.model_validate(master.turbine.payload)
    site = RawSite.model_validate(master.site.payload)
    return (
        MastInfo(measurement_height_m=mast.measurement_height_m, mast_id=mast.id),
        Turbine(
            rated_power_kw=turbine.rated_power_kw,
            hub_height_m=turbine.hub_height_m,
            cut_in_ms=turbine.cut_in_wind_speed_ms,
            cut_out_ms=turbine.cut_out_wind_speed_ms,
            power_curve=tuple(
                PowerCurvePoint(wind_speed_ms=p.wind_speed_ms, power_kw=p.power_kw)
                for p in turbine.power_curve
            ),
        ),
        SiteParams(
            shear_exponent=site.shear_exponent,
            losses=Losses(
                availability=site.losses.availability,
                electrical=site.losses.electrical,
                wake=site.losses.wake,
            ),
            uncertainty=site.uncertainty,
        ),
    )


def _jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _jsonable(getattr(value, f.name))
            for f in dataclasses.fields(value)
            if not (isinstance(value, YieldResult) and f.name == "hours")
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(_jsonable(k)): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    return value


def result_to_json(result: YieldResult) -> dict[str, Any]:
    """Serialise a result for ``calculation.result`` (per-hour data is left out)."""
    data: dict[str, Any] = _jsonable(result)
    data["headline"] = _jsonable(result.headline)
    return data


def _input_hash(rows: list[Measurement], master: MasterSnapshots, gap_policy: GapPolicy) -> str:
    digest = hashlib.sha256()
    header: dict[str, Any] = {
        "calc_version": CALC_VERSION,
        "gap_policy": gap_policy.value,
        "master": master.versions(),
    }
    digest.update(json.dumps(header, sort_keys=True).encode())
    for m in rows:
        digest.update(
            json.dumps(
                [
                    m.ts_utc.isoformat(),
                    m.version,
                    m.raw_wind_speed,
                    m.raw_unit,
                    m.wind_direction_deg,
                ]
            ).encode()
        )
    return digest.hexdigest()


def _causes(
    previous: Calculation | None,
    rows: list[Measurement],
    master: MasterSnapshots,
    gap_policy: GapPolicy,
) -> tuple[list[str], dict[str, Any]]:
    if previous is None:
        return ["initial"], {"initial": True}
    causes: list[str] = []
    details: dict[str, Any] = {}
    since = previous.measurement_run_id or 0
    new = sum(1 for m in rows if m.first_seen_run_id > since)
    revised = sum(1 for m in rows if m.first_seen_run_id <= since < m.last_changed_run_id)
    if new:
        causes.append("new_measurements")
        details["new_hours"] = new
    if revised:
        causes.append("revised_measurements")
        details["revised_hours"] = revised
    old_versions: dict[str, Any] = previous.master_versions
    master_changes = []
    for entity, now in master.versions().items():
        before = old_versions.get(entity)
        if before is None or before.get("content_hash") != now["content_hash"]:
            old = before.get("version") if before else None
            master_changes.append(
                {"entity": entity, "from_version": old, "to_version": now["version"]}
            )
            causes.append(f"master_data_changed: {entity} v{old}→v{now['version']}")
    if master_changes:
        details["master_changes"] = master_changes
    if previous.gap_policy != gap_policy.value:
        causes.append(f"gap_policy_changed: {previous.gap_policy}→{gap_policy.value}")
    if previous.calc_version != CALC_VERSION:
        causes.append(f"method_changed: v{previous.calc_version}→v{CALC_VERSION}")
        details["method_change"] = {
            "from_version": previous.calc_version,
            "to_version": CALC_VERSION,
        }
    if previous.gap_policy != gap_policy.value:
        details["gap_policy_change"] = {"from": previous.gap_policy, "to": gap_policy.value}
    if not causes:
        causes.append("inputs_changed")  # e.g. hours dropped out of the moving window
    return causes, details


def run_calculation(
    factory: sessionmaker[Session],
    gap_policy: GapPolicy,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> CalcOutcome:
    """Compute from the current DB state; store a snapshot if the inputs changed.

    Rows flagged ``future_timestamp`` at ingest never anchor the window; they are
    passed to the core (which drops and counts them) so they show up as a warning.
    """
    now = clock()
    with factory() as session, session.begin():
        master = latest_master_snapshots(session)
        mast_id = master.mast.external_id
        latest = session.scalar(
            select(func.max(Measurement.ts_utc)).where(
                Measurement.mast_id == mast_id, Measurement.quality_flag != _FUTURE
            )
        )
        if latest is None:
            _log.info("calculation_skipped", reason="no measurements")
            return CalcOutcome("skipped", None, reason="no measurements")
        start, end = window_bounds(latest)
        rows = list(
            session.scalars(
                select(Measurement)
                .where(
                    Measurement.mast_id == mast_id,
                    Measurement.ts_utc >= start,
                    Measurement.ts_utc < end,
                )
                .order_by(Measurement.ts_utc)
            )
        )
        rows += session.scalars(
            select(Measurement)
            .where(
                Measurement.mast_id == mast_id,
                Measurement.quality_flag == _FUTURE,
                Measurement.ts_utc >= end,
            )
            .order_by(Measurement.ts_utc)
            .limit(_MAX_FUTURE_ROWS)
        ).all()
        input_hash = _input_hash(rows, master, gap_policy)
        previous = session.scalars(
            select(Calculation).order_by(Calculation.id.desc()).limit(1)
        ).first()
        if previous is not None and previous.input_hash == input_hash:
            _log.info("calculation_unchanged", calculation_id=previous.id)
            return CalcOutcome("unchanged", previous.id)

        mast, turbine, site = domain_inputs(master)
        cleaning = clean(
            (
                core_measurement(
                    raw_timestamp=m.raw_timestamp,
                    raw_wind_speed=m.raw_wind_speed,
                    raw_unit=m.raw_unit,
                    wind_direction_deg=m.wind_direction_deg,
                    version=m.version,
                    raw_updated_at=m.raw_updated_at,
                )
                for m in rows
            ),
            now=now,
        )
        cleaning = dataclasses.replace(
            cleaning, duplicates_resolved=_duplicate_hours(session, mast_id, start, end)
        )
        result = aggregate(cleaning, mast, turbine, site, gap_policy)

        causes, details = _causes(previous, rows, master, gap_policy)
        run_watermark = session.scalar(
            select(func.max(Measurement.last_changed_run_id)).where(Measurement.mast_id == mast_id)
        )
        calc = Calculation(
            computed_at=now,
            cause=", ".join(causes),
            cause_details={"causes": causes, **details},
            input_hash=input_hash,
            calc_version=CALC_VERSION,
            window_start=result.window_start,
            window_end=result.window_end,
            gap_policy=gap_policy.value,
            master_versions=master.versions(),
            measurement_run_id=run_watermark,
            result=result_to_json(result),
            p50=result.p50_mwh,
            p90=result.p90_mwh,
            gross=result.gross_mwh,
            net=result.net_mwh,
            coverage=result.coverage,
            valid_hours=result.valid_hours,
            delta_p50=result.p50_mwh - previous.p50 if previous else None,
            delta_p90=result.p90_mwh - previous.p90 if previous else None,
            previous_id=previous.id if previous else None,
        )
        session.add(calc)
        session.flush()
        _log.info(
            "calculation_created",
            calculation_id=calc.id,
            cause=calc.cause,
            p50_mwh=round(calc.p50, 1),
            p90_mwh=round(calc.p90, 1),
            delta_p50_mwh=round(calc.delta_p50, 3) if calc.delta_p50 is not None else None,
            valid_hours=calc.valid_hours,
        )
        return CalcOutcome("created", calc.id, cause=calc.cause)


def _duplicate_hours(session: Session, mast_id: str, start: datetime, end: datetime) -> int:
    """Hours in the window delivered under more than one timestamp string (e.g. Z vs +02:00)."""
    variants = (
        select(MeasurementRevision.ts_utc, MeasurementRevision.raw_timestamp)
        .where(
            MeasurementRevision.mast_id == mast_id,
            MeasurementRevision.ts_utc >= start,
            MeasurementRevision.ts_utc < end,
        )
        .distinct()
        .subquery()
    )
    total = session.scalar(select(func.count()).select_from(variants)) or 0
    hours = session.scalar(select(func.count(func.distinct(variants.c.ts_utc)))) or 0
    return int(total - hours)
