"""Sync master data and measurements from a ``MeasurementSource`` into the database.

One sync is one database transaction: master data snapshots, measurement revisions,
current rows and the finished ``ingest_run`` record are committed together. If anything
fails, the transaction rolls back and the run is recorded as ``failed`` in a separate
transaction, so state and watermark never move on a failed run.

The first run (no watermark yet) fetches everything. Later runs ask for rows changed
since ``watermark - WATERMARK_OVERLAP``; re-delivered rows are recognised by their
content hash and counted as unchanged.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

import structlog
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from windiq.core import RawMeasurement as CoreMeasurement
from windiq.core.quality import assess, precedence_key
from windiq.db.models import IngestRun, MasterDataSnapshot, Measurement, MeasurementRevision
from windiq.sources.base import MasterData, MeasurementSource, RawMeasurement
from windiq.sources.windiq_api import RequestStats

__all__ = [
    "MAX_ERROR_MESSAGE_LENGTH",
    "WATERMARK_OVERLAP",
    "IngestOutcome",
    "StatsReporter",
    "core_measurement",
    "decode_raw_speed",
    "encode_raw_speed",
    "fail_orphaned_runs",
    "run_ingest",
]

_log = structlog.get_logger(__name__)

WATERMARK_OVERLAP = timedelta(minutes=10)
"""Incremental syncs re-read this much before the watermark to tolerate clock skew."""

MAX_ERROR_MESSAGE_LENGTH = 2000
_ORPHAN_ERROR = "run did not finish (process stopped)"
_CURRENT_ONLY = frozenset({"wind_speed_ms", "quality_flag"})


@runtime_checkable
class StatsReporter(Protocol):
    """Optional source capability: per-run HTTP counters (``WindIQApiClient`` has it)."""

    def reset_stats(self) -> RequestStats:
        """Return the counters collected so far and start a fresh set."""
        ...


@dataclass(slots=True)
class IngestOutcome:
    """Summary of one sync, as stored in ``ingest_run``."""

    run_id: int
    status: str
    sync_mode: str
    rows_seen: int = 0
    rows_new: int = 0
    rows_revised: int = 0
    rows_unchanged: int = 0
    rows_rejected: int = 0
    master_changes: list[str] = field(default_factory=list)
    watermark_before: datetime | None = None
    watermark_after: datetime | None = None
    error: str | None = None


def encode_raw_speed(value: float | str | None) -> str:
    """JSON-encode a raw wind speed, keeping the number/string/null distinction."""
    return json.dumps(value)


def decode_raw_speed(text: str) -> float | int | str | None:
    """Inverse of :func:`encode_raw_speed`; anything unexpected comes back as a string."""
    value = json.loads(text)
    if value is None or (isinstance(value, int | float | str) and not isinstance(value, bool)):
        return value
    return str(value)


def _row_hash(row: RawMeasurement) -> str:
    canonical = json.dumps(
        [
            row.timestamp,
            row.wind_speed,
            row.unit,
            row.wind_direction_deg,
            row.version,
            row.updated_at,
        ],
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def core_measurement(
    *,
    raw_timestamp: str,
    raw_wind_speed: str,
    raw_unit: str | None,
    wind_direction_deg: int | None,
    version: int,
    raw_updated_at: str,
) -> CoreMeasurement:
    """Map a stored row back to the core's raw measurement type."""
    return CoreMeasurement(
        timestamp=raw_timestamp,
        wind_speed=decode_raw_speed(raw_wind_speed),
        unit=raw_unit or "",
        wind_direction_deg=wind_direction_deg,
        version=version,
        updated_at=raw_updated_at,
    )


@dataclass(slots=True)
class _Candidate:
    """A row competing to be the current value of its hour."""

    values: dict[str, Any]
    key: tuple[int, datetime, str, str, str, str, int]

    @property
    def content(self) -> tuple[Any, ...]:
        """Fields that matter for the calculation; a change here is a revision."""
        v = self.values
        return (v["version"], v["raw_wind_speed"], v["raw_unit"], v["wind_direction_deg"])


def _candidate_from_source(row: RawMeasurement, mast_id: str, row_hash: str) -> _Candidate:
    assert row.timestamp_parsed is not None  # guaranteed by RawMeasurement validation
    ts_utc = row.timestamp_parsed.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    speed, flag = assess(row.wind_speed, row.unit)
    values = {
        "mast_id": mast_id,
        "ts_utc": ts_utc,
        "version": row.version,
        "raw_timestamp": row.timestamp,
        "raw_wind_speed": encode_raw_speed(row.wind_speed),
        "raw_unit": row.unit,
        "wind_direction_deg": row.wind_direction_deg,
        "wind_speed_ms": speed,
        "quality_flag": flag.value,
        "raw_updated_at": row.updated_at,
        "source_updated_at": row.updated_at_parsed,
        "row_hash": row_hash,
    }
    core = CoreMeasurement(
        timestamp=row.timestamp,
        wind_speed=row.wind_speed,
        unit=row.unit or "",
        wind_direction_deg=row.wind_direction_deg,
        version=row.version,
        updated_at=row.updated_at,
    )
    return _Candidate(values, precedence_key(core))


def _candidate_from_db(m: Measurement) -> _Candidate:
    core = core_measurement(
        raw_timestamp=m.raw_timestamp,
        raw_wind_speed=m.raw_wind_speed,
        raw_unit=m.raw_unit,
        wind_direction_deg=m.wind_direction_deg,
        version=m.version,
        raw_updated_at=m.raw_updated_at,
    )
    values = {
        "version": m.version,
        "raw_wind_speed": m.raw_wind_speed,
        "raw_unit": m.raw_unit,
        "wind_direction_deg": m.wind_direction_deg,
    }
    return _Candidate(values, precedence_key(core))


@dataclass(slots=True)
class _Counters:
    """Per-run counts. A row is ``new`` if it created an hour, ``revised`` if it replaced
    the current value of an hour, otherwise ``unchanged`` (re-delivered or superseded)."""

    seen: int = 0
    new: int = 0
    revised: int = 0
    rejected: int = 0
    max_updated_at: datetime | None = None

    @property
    def unchanged(self) -> int:
        return self.seen - self.new - self.revised


def _note_updated_at(counters: _Counters, value: datetime | None) -> None:
    if value is None:
        return
    value = value.astimezone(UTC)
    if counters.max_updated_at is None or value > counters.max_updated_at:
        counters.max_updated_at = value


def _apply_page(
    session: Session,
    rows: Sequence[RawMeasurement],
    *,
    mast_id: str,
    run_id: int,
    now: datetime,
    counters: _Counters,
) -> None:
    """Append unseen revisions and update current rows for one page of measurements.

    The current row of an hour is the candidate with the highest core precedence key
    (version, then updated_at), so the result equals what ``core.clean`` would pick.
    """
    hashed = [(row, _row_hash(row)) for row in rows]
    hashes = list({h for _, h in hashed})
    known = set(
        session.scalars(
            select(MeasurementRevision.row_hash).where(
                MeasurementRevision.mast_id == mast_id,
                MeasurementRevision.row_hash.in_(hashes),
            )
        )
    )

    fresh: dict[str, _Candidate] = {}
    for row, row_hash in hashed:
        counters.seen += 1
        _note_updated_at(counters, row.updated_at_parsed)
        if row_hash not in known and row_hash not in fresh:
            fresh[row_hash] = _candidate_from_source(row, mast_id, row_hash)
    if not fresh:
        return

    revision_rows = [
        {
            **{k: v for k, v in c.values.items() if k not in _CURRENT_ONLY},
            "fetched_at": now,
            "ingest_run_id": run_id,
        }
        for c in fresh.values()
    ]
    session.execute(
        insert(MeasurementRevision)
        .values(revision_rows)
        .on_conflict_do_nothing(index_elements=["mast_id", "row_hash"])
    )

    hours = {c.values["ts_utc"] for c in fresh.values()}
    current: dict[datetime, _Candidate] = {
        m.ts_utc: _candidate_from_db(m)
        for m in session.scalars(
            select(Measurement).where(Measurement.mast_id == mast_id, Measurement.ts_utc.in_(hours))
        )
    }
    previous = dict(current)
    winners: dict[datetime, _Candidate] = {}
    for candidate in fresh.values():
        hour = candidate.values["ts_utc"]
        best = current.get(hour)
        if best is None or candidate.key > best.key:
            current[hour] = candidate
            winners[hour] = candidate

    for hour, candidate in winners.items():
        before = previous.get(hour)
        changed = before is None or before.content != candidate.content
        if before is None:
            counters.new += 1
        elif changed:
            counters.revised += 1
        markers = {"last_changed_at": now, "last_changed_run_id": run_id}
        stmt = insert(Measurement).values(
            **candidate.values, **markers, first_seen_at=now, first_seen_run_id=run_id
        )
        # Same content (e.g. only updated_at touched): refresh raw fields, keep change markers.
        update_cols = [k for k in candidate.values if k not in ("mast_id", "ts_utc")]
        if changed:
            update_cols += list(markers)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=["mast_id", "ts_utc"],
                set_={k: stmt.excluded[k] for k in update_cols},
            )
        )


def _store_master_data(
    session: Session, master: MasterData, run_id: int, now: datetime
) -> list[str]:
    """Insert a snapshot for every entity whose (version, payload) changed; describe changes."""
    changes: list[str] = []
    entities: list[tuple[str, str, int | None, dict[str, Any], datetime | None]] = [
        ("mast", master.mast.id, None, master.mast.source_payload, None),
        (
            "turbine",
            master.turbine.id,
            master.turbine.version,
            master.turbine.source_payload,
            master.turbine.updated_at_parsed,
        ),
        (
            "site",
            master.site.id,
            master.site.version,
            master.site.source_payload,
            master.site.updated_at_parsed,
        ),
    ]
    for entity, external_id, upstream_version, payload, updated_at in entities:
        content_hash = _payload_hash(payload)
        latest = session.scalars(
            select(MasterDataSnapshot)
            .where(MasterDataSnapshot.entity == entity)
            .order_by(MasterDataSnapshot.id.desc())
            .limit(1)
        ).first()
        if upstream_version is None:  # unversioned: local counter bumped on payload change
            if latest is not None and latest.content_hash == content_hash:
                continue
            version = (latest.version + 1) if latest is not None else 1
        else:
            version = upstream_version
            if (
                latest is not None
                and latest.version == version
                and latest.content_hash == content_hash
                and latest.external_id == external_id
            ):
                continue
        session.add(
            MasterDataSnapshot(
                entity=entity,
                external_id=external_id,
                version=version,
                content_hash=content_hash,
                payload=payload,
                source_updated_at=updated_at,
                fetched_at=now,
                ingest_run_id=run_id,
            )
        )
        if latest is None:
            changes.append(f"{entity} v{version} (initial)")
        elif latest.version != version:
            changes.append(f"{entity} v{latest.version}→v{version}")
        else:
            changes.append(f"{entity} v{version} (content changed)")
    return changes


def _last_watermark(session: Session) -> datetime | None:
    return session.scalars(
        select(IngestRun.watermark_after)
        .where(IngestRun.status.in_(("ok", "partial")), IngestRun.watermark_after.is_not(None))
        .order_by(IngestRun.id.desc())
        .limit(1)
    ).first()


def _http_counters(source: object) -> dict[str, Any]:
    if isinstance(source, StatsReporter):
        stats = source.reset_stats()
        return {
            "http_requests": stats.requests,
            "http_errors": stats.errors,
            "retries": stats.retries,
            "http_stats": stats.snapshot(),
        }
    return {}


def _truncate(message: str) -> str:
    return (
        message if len(message) <= MAX_ERROR_MESSAGE_LENGTH else message[:MAX_ERROR_MESSAGE_LENGTH]
    )


def fail_orphaned_runs(factory: sessionmaker[Session], now: datetime | None = None) -> int:
    """Mark runs left in ``running`` by a killed process as failed; return how many."""
    now = now or datetime.now(UTC)
    with factory() as session, session.begin():
        result = session.execute(
            update(IngestRun)
            .where(IngestRun.status == "running")
            .values(status="failed", finished_at=now, error_message=_ORPHAN_ERROR)
        )
        return int(result.rowcount)  # type: ignore[attr-defined]


def run_ingest(
    factory: sessionmaker[Session],
    source: MeasurementSource,
    *,
    trigger: str = "worker",
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> IngestOutcome:
    """Run one sync. Returns the outcome; on failure records it and re-raises."""
    if isinstance(source, StatsReporter):
        source.reset_stats()  # count only this run
    started = clock()
    with factory() as session, session.begin():
        watermark = _last_watermark(session)
        run = IngestRun(
            started_at=started,
            status="running",
            trigger=trigger,
            sync_mode="incremental" if watermark is not None else "full",
            watermark_before=watermark,
        )
        session.add(run)
        session.flush()
        run_id = run.id
    outcome = IngestOutcome(
        run_id=run_id,
        status="running",
        sync_mode="incremental" if watermark is not None else "full",
        watermark_before=watermark,
    )
    log = _log.bind(run_id=run_id, sync_mode=outcome.sync_mode)
    log.info("ingest_started", watermark=watermark.isoformat() if watermark else None)

    counters = _Counters()
    http: dict[str, Any] | None = None  # captured once, so a failed commit keeps the numbers
    try:
        with factory() as session, session.begin():
            now = clock()
            master = source.fetch_master_data()
            outcome.master_changes = _store_master_data(session, master, run_id, now)
            mast_id = master.mast.id
            updated_since = watermark - WATERMARK_OVERLAP if watermark is not None else None
            for page in source.iter_measurement_pages(updated_since=updated_since):
                counters.rejected += len(page.rejected)
                if page.data:
                    _apply_page(
                        session,
                        page.data,
                        mast_id=mast_id,
                        run_id=run_id,
                        now=now,
                        counters=counters,
                    )
            watermark_after = _max_dt(watermark, counters.max_updated_at)
            status = "partial" if counters.rejected else "ok"
            http = _http_counters(source)
            session.execute(
                update(IngestRun)
                .where(IngestRun.id == run_id)
                .values(
                    status=status,
                    finished_at=clock(),
                    rows_seen=counters.seen,
                    rows_new=counters.new,
                    rows_revised=counters.revised,
                    rows_unchanged=counters.unchanged,
                    rows_rejected=counters.rejected,
                    master_changes=outcome.master_changes,
                    watermark_after=watermark_after,
                    **http,
                )
            )
    except Exception as exc:
        message = _truncate(f"{type(exc).__name__}: {exc}")
        with factory() as session, session.begin():
            session.execute(
                update(IngestRun)
                .where(IngestRun.id == run_id)
                .values(
                    status="failed",
                    finished_at=clock(),
                    rows_seen=counters.seen,
                    rows_rejected=counters.rejected,
                    error_message=message,
                    watermark_after=watermark,
                    **(http if http is not None else _http_counters(source)),
                )
            )
        log.warning("ingest_failed", error=message, rows_seen=counters.seen)
        raise

    outcome.status = status
    outcome.rows_seen = counters.seen
    outcome.rows_new = counters.new
    outcome.rows_revised = counters.revised
    outcome.rows_unchanged = counters.unchanged
    outcome.rows_rejected = counters.rejected
    outcome.watermark_after = watermark_after
    log.info(
        "ingest_finished",
        status=status,
        rows_seen=counters.seen,
        rows_new=counters.new,
        rows_revised=counters.revised,
        rows_unchanged=counters.unchanged,
        rows_rejected=counters.rejected,
        master_changes=outcome.master_changes,
    )
    return outcome


def _max_dt(*values: datetime | None) -> datetime | None:
    present: Iterable[datetime] = (v for v in values if v is not None)
    return max(present, default=None)
