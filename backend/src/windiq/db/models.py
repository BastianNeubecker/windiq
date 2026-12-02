"""SQLAlchemy ORM models.

Tables:
- ``master_data_snapshot``: one row per distinct version of mast, turbine or site.
- ``measurement_revision``: append-only log of every distinct raw row ever received.
- ``measurement``: the current row per (mast, UTC hour), derived from the revisions.
- ``ingest_run``: one row per worker cycle (sync + calculation outcome).
- ``calculation``: yield snapshots, written only when the inputs change.

Raw wind speeds are stored JSON-encoded (``7.5``, ``"7,5"``, ``null``) so that the
number/string distinction needed by the quality checks survives the round trip.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "Base",
    "Calculation",
    "IngestRun",
    "MasterDataSnapshot",
    "Measurement",
    "MeasurementRevision",
]

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

Timestamp = DateTime(timezone=True)


class Base(DeclarativeBase):
    """Declarative base with deterministic constraint names for Alembic."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSONB, list[Any]: JSONB}


class MasterDataSnapshot(Base):
    """One distinct version of a master data entity.

    Turbine and site carry an upstream ``version``. The mast is unversioned upstream,
    so its version is a local counter bumped whenever the payload hash changes (a
    payload seen before gets its earlier version back).

    A payload served again later (e.g. upstream rolls back v50 -> v49) reuses its row;
    ``last_seen_run_id``/``last_seen_at`` are refreshed on every sync. The *current*
    master data of an entity is the row seen most recently, i.e. what the source
    serves now, not the highest version.
    """

    __tablename__ = "master_data_snapshot"
    __table_args__ = (
        UniqueConstraint("entity", "external_id", "version", "content_hash"),
        Index("ix_master_data_snapshot_entity_id", "entity", "id"),
        Index("ix_master_data_snapshot_entity_last_seen", "entity", "last_seen_run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]]
    source_updated_at: Mapped[datetime | None] = mapped_column(Timestamp)
    fetched_at: Mapped[datetime] = mapped_column(Timestamp)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_run.id"))
    last_seen_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_seen_run_id: Mapped[int | None] = mapped_column(Integer)


class MeasurementRevision(Base):
    """Append-only history: every distinct raw row, identified by a hash of its content."""

    __tablename__ = "measurement_revision"
    __table_args__ = (
        UniqueConstraint("mast_id", "row_hash"),
        Index("ix_measurement_revision_mast_ts", "mast_id", "ts_utc"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    mast_id: Mapped[str] = mapped_column(String(128))
    ts_utc: Mapped[datetime] = mapped_column(Timestamp)
    version: Mapped[int] = mapped_column(Integer)
    raw_timestamp: Mapped[str] = mapped_column(String(64))
    raw_wind_speed: Mapped[str] = mapped_column(Text)
    raw_unit: Mapped[str | None] = mapped_column(String(32))
    wind_direction_deg: Mapped[int | None] = mapped_column(Integer)
    raw_updated_at: Mapped[str] = mapped_column(String(64))
    source_updated_at: Mapped[datetime | None] = mapped_column(Timestamp)
    row_hash: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(Timestamp)
    ingest_run_id: Mapped[int] = mapped_column(ForeignKey("ingest_run.id"))


class Measurement(Base):
    """Current value per mast and UTC hour, with its quality classification."""

    __tablename__ = "measurement"
    __table_args__ = (Index("ix_measurement_ts_utc", "ts_utc"),)  # API range queries

    mast_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    ts_utc: Mapped[datetime] = mapped_column(Timestamp, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    raw_timestamp: Mapped[str] = mapped_column(String(64))
    raw_wind_speed: Mapped[str] = mapped_column(Text)
    raw_unit: Mapped[str | None] = mapped_column(String(32))
    wind_direction_deg: Mapped[int | None] = mapped_column(Integer)
    wind_speed_ms: Mapped[float | None] = mapped_column(Float)
    quality_flag: Mapped[str] = mapped_column(String(32))
    raw_updated_at: Mapped[str] = mapped_column(String(64))
    source_updated_at: Mapped[datetime | None] = mapped_column(Timestamp)
    row_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(Timestamp)
    last_changed_at: Mapped[datetime] = mapped_column(Timestamp)
    first_seen_run_id: Mapped[int] = mapped_column(ForeignKey("ingest_run.id"), index=True)
    last_changed_run_id: Mapped[int] = mapped_column(ForeignKey("ingest_run.id"), index=True)


class IngestRun(Base):
    """One worker cycle: sync counters, HTTP stats and the calculation outcome.

    ``status`` is ``running`` while in progress, then ``ok`` (complete), ``partial``
    (complete, but some rows were rejected) or ``failed`` (no state was changed).
    """

    __tablename__ = "ingest_run"
    __table_args__ = (Index("ix_ingest_run_status_id", "status", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(Timestamp, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)
    status: Mapped[str] = mapped_column(String(16))
    trigger: Mapped[str] = mapped_column(String(32))  # worker | initial | reconcile | ...
    sync_mode: Mapped[str | None] = mapped_column(String(16))
    rows_seen: Mapped[int] = mapped_column(Integer, default=0)
    rows_new: Mapped[int] = mapped_column(Integer, default=0)
    rows_revised: Mapped[int] = mapped_column(Integer, default=0)
    rows_unchanged: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    master_changes: Mapped[list[Any]] = mapped_column(default=list)
    http_requests: Mapped[int] = mapped_column(Integer, default=0)
    http_errors: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    http_stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    watermark_before: Mapped[datetime | None] = mapped_column(Timestamp)
    watermark_after: Mapped[datetime | None] = mapped_column(Timestamp)
    calculation_status: Mapped[str | None] = mapped_column(String(16))
    calculation_id: Mapped[int | None] = mapped_column(ForeignKey("calculation.id"))
    calculation_error: Mapped[str | None] = mapped_column(Text)


class Calculation(Base):
    """A yield snapshot. Written only when ``input_hash`` differs from the latest one."""

    __tablename__ = "calculation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(Timestamp, index=True)
    cause: Mapped[str] = mapped_column(Text)
    cause_details: Mapped[dict[str, Any]]
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    calc_version: Mapped[int] = mapped_column(Integer)
    window_start: Mapped[datetime] = mapped_column(Timestamp)
    window_end: Mapped[datetime] = mapped_column(Timestamp)
    gap_policy: Mapped[str] = mapped_column(String(16))
    master_versions: Mapped[dict[str, Any]]
    measurement_run_id: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict[str, Any]]
    p50: Mapped[float] = mapped_column(Float)
    p90: Mapped[float] = mapped_column(Float)
    gross: Mapped[float] = mapped_column(Float)
    net: Mapped[float] = mapped_column(Float)
    coverage: Mapped[float] = mapped_column(Float)
    valid_hours: Mapped[int] = mapped_column(Integer)
    delta_p50: Mapped[float | None] = mapped_column(Float)
    delta_p90: Mapped[float | None] = mapped_column(Float)
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("calculation.id"))
