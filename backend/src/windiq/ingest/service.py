"""Sync master data and measurements from a ``MeasurementSource`` into the database.

One sync is one database transaction: master data snapshots, measurement revisions,
current rows and the finished ``ingest_run`` record are committed together. If anything
fails, the transaction rolls back and the run is recorded as ``failed`` in a separate
transaction, so state and watermark never move on a failed run.

Bad upstream data does not fail a sync: the source models mirror the column limits, so a
measurement row the database could not hold is rejected on its own (``rows_rejected``,
run status ``partial``), and a master data payload the models reject is skipped while the
previously stored version stays current (status ``partial``, reason in ``error_message``).

The first run (no watermark yet) fetches everything. Later runs ask for rows changed
since ``watermark - WATERMARK_OVERLAP``; re-delivered rows are recognised by their
content hash and counted as unchanged.

Offset cursors can skip a row when the data shifts between two page requests (the
oldest hour rolls off during a full sync, or a revised row moves in ``updated_at``
order during a multi-page incremental sync). Rather than trying to detect that per
page, a *reconciliation* (full sync, trigger ``reconcile``) runs periodically
(``FULL_RESYNC_INTERVAL``, and on the first cycle of a worker process). Re-delivered
rows are cheap no-ops thanks to the content hash, and anything skipped is picked up.

Concurrency: worker cycles are serialised with a PostgreSQL advisory lock
(:func:`worker_lock`); the current-row upsert is additionally guarded so that a
lower-precedence row can never overwrite a higher one.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

import structlog
from pydantic import BaseModel
from sqlalchemy import Engine, and_, func, literal, or_, select, text, update
from sqlalchemy.dialects.postgresql import TIMESTAMP, insert
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session, sessionmaker

from windiq.core import QualityFlag
from windiq.core import RawMeasurement as CoreMeasurement
from windiq.core.quality import MAX_FUTURE_SKEW, assess, is_future, parse_utc, precedence_key
from windiq.db.models import IngestRun, MasterDataSnapshot, Measurement, MeasurementRevision
from windiq.logging import scrub_text
from windiq.sources.base import (
    MasterData,
    MeasurementSource,
    RawMast,
    RawMeasurement,
    RawSite,
    RawTurbine,
    SourceProtocolError,
)
from windiq.sources.windiq_api import RequestStats

__all__ = [
    "FULL_RESYNC_INTERVAL",
    "MAX_ERROR_MESSAGE_LENGTH",
    "WATERMARK_OVERLAP",
    "WORKER_LOCK_KEY",
    "IngestOutcome",
    "StatsReporter",
    "core_measurement",
    "current_master_snapshot",
    "decode_raw_speed",
    "encode_raw_speed",
    "fail_orphaned_runs",
    "public_error_message",
    "run_ingest",
    "worker_lock",
]

_log = structlog.get_logger(__name__)

WATERMARK_OVERLAP = timedelta(minutes=10)
"""Incremental syncs re-read this much before the watermark to tolerate clock skew."""

FULL_RESYNC_INTERVAL = timedelta(hours=24)
"""Default age of the last successful full sync after which a reconciliation runs."""

WORKER_LOCK_KEY = 0x57494E44_49510001
"""PostgreSQL advisory lock key that serialises worker cycles across processes."""

MAX_ERROR_MESSAGE_LENGTH = 2000
_FUTURE = QualityFlag.FUTURE_TIMESTAMP.value
_MAX_FUTURE_REASSESS = 1000
_MIN_TS = literal("-infinity").cast(TIMESTAMP(timezone=True))
_ORPHAN_ERROR = "run did not finish (process stopped)"
_CURRENT_ONLY = frozenset({"wind_speed_ms", "quality_flag"})
_MAX_DB_ERROR_TEXT = 200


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
    trigger: str = "worker"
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


def _candidate_from_source(
    row: RawMeasurement, mast_id: str, row_hash: str, now: datetime
) -> _Candidate:
    assert row.timestamp_parsed is not None  # guaranteed by RawMeasurement validation
    ts_utc = row.timestamp_parsed.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    speed, flag = assess(row.wind_speed, row.unit)
    if is_future(row.timestamp_parsed, now):
        speed, flag = None, QualityFlag.FUTURE_TIMESTAMP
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
    future_updated_at: int = 0
    """Rows whose ``updated_at`` lies beyond ``now + MAX_FUTURE_SKEW``; they never move the
    watermark (a single ``updated_at=9999-...`` row would otherwise stop incremental sync)."""

    @property
    def unchanged(self) -> int:
        return self.seen - self.new - self.revised


def _note_updated_at(counters: _Counters, value: datetime | None, now: datetime) -> None:
    if value is None:
        return
    value = value.astimezone(UTC)
    if is_future(value, now):
        counters.future_updated_at += 1
        return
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
        _note_updated_at(counters, row.updated_at_parsed, now)
        if row_hash not in known and row_hash not in fresh:
            fresh[row_hash] = _candidate_from_source(row, mast_id, row_hash, now)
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
        if not _upsert_current(session, candidate.values, run_id=run_id, now=now, changed=changed):
            continue  # a higher-precedence row was committed concurrently
        if before is None:
            counters.new += 1
        elif changed:
            counters.revised += 1


def _upsert_current(
    session: Session, values: dict[str, Any], *, run_id: int, now: datetime, changed: bool
) -> bool:
    """Insert or replace the current row of an hour; return False if the stored row wins.

    The ``WHERE`` mirrors ``core.precedence_key`` (version, then updated_at), so even a
    writer working from a stale read never replaces a higher-precedence row.
    """
    markers = {"last_changed_at": now, "last_changed_run_id": run_id}
    stmt = insert(Measurement).values(
        **values, **markers, first_seen_at=now, first_seen_run_id=run_id
    )
    # Same content (e.g. only updated_at touched): refresh raw fields, keep change markers.
    update_cols = [k for k in values if k not in ("mast_id", "ts_utc")]
    if changed:
        update_cols += list(markers)
    excluded = stmt.excluded
    written = session.execute(
        stmt.on_conflict_do_update(
            index_elements=["mast_id", "ts_utc"],
            set_={k: excluded[k] for k in update_cols},
            where=or_(
                excluded.version > Measurement.version,
                and_(
                    excluded.version == Measurement.version,
                    func.coalesce(excluded.source_updated_at, _MIN_TS)
                    >= func.coalesce(Measurement.source_updated_at, _MIN_TS),
                ),
            ),
        ).returning(Measurement.ts_utc)
    ).first()
    return written is not None  # no row: the WHERE kept the stored row


def _reassess_future_rows(session: Session, mast_id: str, now: datetime) -> int:
    """Re-classify rows flagged ``future_timestamp`` whose time has come; return count."""
    rows = session.scalars(
        select(Measurement)
        .where(Measurement.mast_id == mast_id, Measurement.quality_flag == _FUTURE)
        .order_by(Measurement.ts_utc)
        .limit(_MAX_FUTURE_REASSESS)
    ).all()
    healed = 0
    for m in rows:
        moment = parse_utc(m.raw_timestamp)
        if moment is None or is_future(moment, now):
            continue
        speed, flag = assess(decode_raw_speed(m.raw_wind_speed), m.raw_unit)
        m.wind_speed_ms, m.quality_flag = speed, flag.value
        healed += 1
    return healed


def current_master_snapshot(session: Session, entity: str) -> MasterDataSnapshot | None:
    """The snapshot of ``entity`` the source served most recently (None before the first)."""
    return session.scalars(
        select(MasterDataSnapshot)
        .where(MasterDataSnapshot.entity == entity)
        .order_by(
            MasterDataSnapshot.last_seen_run_id.desc().nulls_last(),
            MasterDataSnapshot.id.desc(),
        )
        .limit(1)
    ).first()


def _mast_version(session: Session, external_id: str, content_hash: str) -> int:
    """Local version for the unversioned mast: reuse a known payload's, else max + 1."""
    known = session.scalar(
        select(MasterDataSnapshot.version)
        .where(
            MasterDataSnapshot.entity == "mast",
            MasterDataSnapshot.external_id == external_id,
            MasterDataSnapshot.content_hash == content_hash,
        )
        .order_by(MasterDataSnapshot.id.desc())
        .limit(1)
    )
    if known is not None:
        return int(known)
    highest = session.scalar(
        select(func.max(MasterDataSnapshot.version)).where(MasterDataSnapshot.entity == "mast")
    )
    return int(highest or 0) + 1


def _fetch_or_keep[M: BaseModel](
    session: Session,
    entity: str,
    fetch: Callable[[], M],
    model: type[M],
    rejected: list[str],
) -> M:
    """Fetch one master data entity; if the source rejects its payload, keep the stored one.

    Only payload errors (``SourceProtocolError``) fall back; an unreachable source still
    fails the run. Without a stored version (first sync) the error propagates.
    """
    try:
        return fetch()
    except SourceProtocolError as exc:
        previous = current_master_snapshot(session, entity)
        if previous is None:
            raise
        _log.error(
            "master_data_rejected",
            entity=entity,
            error=str(exc),
            kept_version=previous.version,
            kept_snapshot_id=previous.id,
        )
        rejected.append(f"{entity}: {exc}")
        return model.model_validate(previous.payload)


def _fetch_master_data(session: Session, source: MeasurementSource) -> tuple[MasterData, list[str]]:
    """Mast, turbine and site; returns the data and the rejection reasons (if any)."""
    rejected: list[str] = []
    master = MasterData(
        mast=_fetch_or_keep(session, "mast", source.fetch_mast, RawMast, rejected),
        turbine=_fetch_or_keep(session, "turbine", source.fetch_turbine, RawTurbine, rejected),
        site=_fetch_or_keep(session, "site", source.fetch_site, RawSite, rejected),
    )
    return master, rejected


def _store_master_data(
    session: Session, master: MasterData, run_id: int, now: datetime
) -> list[str]:
    """Record what the source serves now; describe entities whose current snapshot changed.

    Idempotent: a payload seen before (same entity, id, version and hash) reuses its
    row and only refreshes ``last_seen_*``, so an upstream rollback (v50 -> v49) makes
    v49 current again instead of violating the unique key. A version going backwards
    is logged as a warning and reported like any other change (``turbine v50→v49``).
    """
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
        current = current_master_snapshot(session, entity)
        if upstream_version is None:
            version = _mast_version(session, external_id, content_hash)
        else:
            version = upstream_version
        stmt = insert(MasterDataSnapshot).values(
            entity=entity,
            external_id=external_id,
            version=version,
            content_hash=content_hash,
            payload=payload,
            source_updated_at=updated_at,
            fetched_at=now,
            ingest_run_id=run_id,
            last_seen_at=now,
            last_seen_run_id=run_id,
        )
        snapshot_id = session.execute(
            stmt.on_conflict_do_update(
                index_elements=["entity", "external_id", "version", "content_hash"],
                set_={
                    "last_seen_at": stmt.excluded.last_seen_at,
                    "last_seen_run_id": stmt.excluded.last_seen_run_id,
                },
            ).returning(MasterDataSnapshot.id)
        ).scalar_one()
        if current is not None and current.id == snapshot_id:
            continue
        if current is None:
            changes.append(f"{entity} v{version} (initial)")
        elif current.version != version:
            changes.append(f"{entity} v{current.version}→v{version}")
            if upstream_version is not None and version < current.version:
                _log.warning(
                    "master_data_version_regressed",
                    entity=entity,
                    from_version=current.version,
                    to_version=version,
                )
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
    # Mask before cutting: a secret straddling the cut would leave an unmatchable prefix.
    return scrub_text(message)[:MAX_ERROR_MESSAGE_LENGTH]


def public_error_message(exc: BaseException) -> str:
    """Error text safe to store in ``ingest_run`` (served publicly by ``/api/v1/runs``).

    SQLAlchemy statement errors render the SQL statement and its bound parameters; only
    the exception class and the first line of the driver message are kept. The full text
    belongs in the (scrubbed) logs.
    """
    if isinstance(exc, StatementError):
        orig = exc.orig
        if orig is None:
            return type(exc).__name__
        first_line = (str(orig).strip().splitlines() or [""])[0][:_MAX_DB_ERROR_TEXT]
        return f"{type(exc).__name__}: {type(orig).__name__}: {first_line}".rstrip(": ")
    return f"{type(exc).__name__}: {exc}"


def _last_full_sync(session: Session) -> datetime | None:
    return session.scalar(
        select(func.max(IngestRun.started_at)).where(
            IngestRun.status.in_(("ok", "partial")), IngestRun.sync_mode == "full"
        )
    )


@contextmanager
def worker_lock(factory: sessionmaker[Session]) -> Iterator[bool]:
    """Try to take the cross-process worker lock; yield whether it was acquired.

    Session-level advisory lock on a dedicated connection, held until the block exits
    (or the connection dies, in which case PostgreSQL releases it).
    """
    engine: Engine = factory.kw["bind"]
    with engine.connect() as conn:
        acquired = bool(
            conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK_KEY})
        )
        conn.commit()  # end the implicit transaction; the lock is session-scoped
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK_KEY})
                    conn.commit()
                except Exception:  # pragma: no cover - connection lost
                    conn.invalidate()  # closing the connection releases the lock
                    _log.warning("worker_lock_release_failed")


def fail_orphaned_runs(
    factory: sessionmaker[Session], now: datetime | None = None, *, lock_held: bool = False
) -> int:
    """Mark runs left in ``running`` by a killed process as failed; return how many.

    Only safe while no other worker is mid-cycle, so this takes the worker lock (or
    trusts ``lock_held``) and does nothing if another worker holds it.
    """
    if not lock_held:
        with worker_lock(factory) as acquired:
            if not acquired:
                _log.info("orphan_check_skipped", reason="another worker holds the lock")
                return 0
            return fail_orphaned_runs(factory, now, lock_held=True)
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
    full_resync_interval: timedelta | None = FULL_RESYNC_INTERVAL,
    force_full: bool = False,
) -> IngestOutcome:
    """Run one sync. Returns the outcome; on failure records it and re-raises.

    The sync is a full one (``updated_since`` unset) when there is no watermark yet
    (trigger ``initial``), when ``force_full`` is set, or when the last successful full
    sync is older than ``full_resync_interval`` (trigger ``reconcile``).
    """
    if isinstance(source, StatsReporter):
        source.reset_stats()  # count only this run
    started = clock()
    with factory() as session, session.begin():
        watermark = _last_watermark(session)
        if watermark is not None and is_future(watermark, started):
            # Stored by a release without the future-updated_at guard: clamp it and
            # reconcile, otherwise incremental syncs would never see a change again.
            _log.warning("watermark_in_future", watermark=watermark.isoformat())
            watermark, force_full = started, True
        if watermark is None:
            full, trigger = True, "initial"
        else:
            last_full = _last_full_sync(session)
            due = full_resync_interval is not None and (
                last_full is None or started - last_full >= full_resync_interval
            )
            full = force_full or due
            if full:
                trigger = "reconcile"
        sync_mode = "full" if full else "incremental"
        run = IngestRun(
            started_at=started,
            status="running",
            trigger=trigger,
            sync_mode=sync_mode,
            watermark_before=watermark,
        )
        session.add(run)
        session.flush()
        run_id = run.id
    outcome = IngestOutcome(
        run_id=run_id,
        status="running",
        sync_mode=sync_mode,
        trigger=trigger,
        watermark_before=watermark,
    )
    log = _log.bind(run_id=run_id, sync_mode=sync_mode, trigger=trigger)
    log.info("ingest_started", watermark=watermark.isoformat() if watermark else None)

    counters = _Counters()
    http: dict[str, Any] | None = None  # captured once, so a failed commit keeps the numbers
    try:
        with factory() as session, session.begin():
            now = clock()
            master, master_rejected = _fetch_master_data(session, source)
            outcome.master_changes = _store_master_data(session, master, run_id, now)
            mast_id = master.mast.id
            # A multi-page incremental sync can still skip a row that moves between pages
            # (offset cursor); the periodic reconciliation heals that.
            updated_since = (
                watermark - WATERMARK_OVERLAP if watermark is not None and not full else None
            )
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
            healed = _reassess_future_rows(session, mast_id, now)
            if healed:
                log.info("future_rows_reassessed", count=healed)
            if counters.future_updated_at:
                log.warning(
                    "future_updated_at_ignored_for_watermark",
                    count=counters.future_updated_at,
                    limit=(now + MAX_FUTURE_SKEW).isoformat(),
                )
            watermark_after = _max_dt(watermark, counters.max_updated_at)
            status = "partial" if counters.rejected or master_rejected else "ok"
            error_message = (
                _truncate(
                    "master data rejected, previous version kept: " + "; ".join(master_rejected)
                )
                if master_rejected
                else None
            )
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
                    error_message=error_message,
                    **http,
                )
            )
    except Exception as exc:
        message = _truncate(public_error_message(exc))
        if isinstance(exc, StatementError):
            # Full statement for diagnosis; the log pipeline masks secrets as well.
            log.error("ingest_database_error", detail=_truncate(str(exc)))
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
    outcome.error = error_message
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
