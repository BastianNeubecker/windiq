"""Initial schema: master data snapshots, measurement history and current values,
ingest runs and calculation snapshots.

Revision ID: 9ed788e5e422
Revises:
Create Date: 2026-12-02 23:35:26.589716+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9ed788e5e422"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "calculation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cause", sa.Text(), nullable=False),
        sa.Column("cause_details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("calc_version", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gap_policy", sa.String(length=16), nullable=False),
        sa.Column("master_versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("measurement_run_id", sa.Integer(), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("p50", sa.Float(), nullable=False),
        sa.Column("p90", sa.Float(), nullable=False),
        sa.Column("gross", sa.Float(), nullable=False),
        sa.Column("net", sa.Float(), nullable=False),
        sa.Column("coverage", sa.Float(), nullable=False),
        sa.Column("valid_hours", sa.Integer(), nullable=False),
        sa.Column("delta_p50", sa.Float(), nullable=True),
        sa.Column("delta_p90", sa.Float(), nullable=True),
        sa.Column("previous_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["previous_id"], ["calculation.id"], name=op.f("fk_calculation_previous_id_calculation")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calculation")),
    )
    op.create_index(
        op.f("ix_calculation_computed_at"), "calculation", ["computed_at"], unique=False
    )
    op.create_index(op.f("ix_calculation_input_hash"), "calculation", ["input_hash"], unique=False)
    op.create_table(
        "ingest_run",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("trigger", sa.String(length=32), nullable=False),
        sa.Column("sync_mode", sa.String(length=16), nullable=True),
        sa.Column("rows_seen", sa.Integer(), nullable=False),
        sa.Column("rows_new", sa.Integer(), nullable=False),
        sa.Column("rows_revised", sa.Integer(), nullable=False),
        sa.Column("rows_unchanged", sa.Integer(), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), nullable=False),
        sa.Column("master_changes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("http_requests", sa.Integer(), nullable=False),
        sa.Column("http_errors", sa.Integer(), nullable=False),
        sa.Column("retries", sa.Integer(), nullable=False),
        sa.Column("http_stats", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("watermark_before", sa.DateTime(timezone=True), nullable=True),
        sa.Column("watermark_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("calculation_status", sa.String(length=16), nullable=True),
        sa.Column("calculation_id", sa.Integer(), nullable=True),
        sa.Column("calculation_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["calculation_id"],
            ["calculation.id"],
            name=op.f("fk_ingest_run_calculation_id_calculation"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingest_run")),
    )
    op.create_index(op.f("ix_ingest_run_started_at"), "ingest_run", ["started_at"], unique=False)
    op.create_index("ix_ingest_run_status_id", "ingest_run", ["status", "id"], unique=False)
    op.create_table(
        "master_data_snapshot",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity", sa.String(length=16), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingest_run_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["ingest_run_id"],
            ["ingest_run.id"],
            name=op.f("fk_master_data_snapshot_ingest_run_id_ingest_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_master_data_snapshot")),
        sa.UniqueConstraint(
            "entity",
            "external_id",
            "version",
            "content_hash",
            name=op.f("uq_master_data_snapshot_entity_external_id_version_content_hash"),
        ),
    )
    op.create_index(
        "ix_master_data_snapshot_entity_id", "master_data_snapshot", ["entity", "id"], unique=False
    )
    op.create_table(
        "measurement",
        sa.Column("mast_id", sa.String(length=128), nullable=False),
        sa.Column("ts_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("raw_timestamp", sa.String(length=64), nullable=False),
        sa.Column("raw_wind_speed", sa.Text(), nullable=False),
        sa.Column("raw_unit", sa.String(length=32), nullable=True),
        sa.Column("wind_direction_deg", sa.Integer(), nullable=True),
        sa.Column("wind_speed_ms", sa.Float(), nullable=True),
        sa.Column("quality_flag", sa.String(length=32), nullable=False),
        sa.Column("raw_updated_at", sa.String(length=64), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_hash", sa.String(length=64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_seen_run_id", sa.Integer(), nullable=False),
        sa.Column("last_changed_run_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["first_seen_run_id"],
            ["ingest_run.id"],
            name=op.f("fk_measurement_first_seen_run_id_ingest_run"),
        ),
        sa.ForeignKeyConstraint(
            ["last_changed_run_id"],
            ["ingest_run.id"],
            name=op.f("fk_measurement_last_changed_run_id_ingest_run"),
        ),
        sa.PrimaryKeyConstraint("mast_id", "ts_utc", name=op.f("pk_measurement")),
    )
    op.create_index(
        op.f("ix_measurement_first_seen_run_id"), "measurement", ["first_seen_run_id"], unique=False
    )
    op.create_index(
        op.f("ix_measurement_last_changed_run_id"),
        "measurement",
        ["last_changed_run_id"],
        unique=False,
    )
    op.create_index("ix_measurement_ts_utc", "measurement", ["ts_utc"], unique=False)
    op.create_table(
        "measurement_revision",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("mast_id", sa.String(length=128), nullable=False),
        sa.Column("ts_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("raw_timestamp", sa.String(length=64), nullable=False),
        sa.Column("raw_wind_speed", sa.Text(), nullable=False),
        sa.Column("raw_unit", sa.String(length=32), nullable=True),
        sa.Column("wind_direction_deg", sa.Integer(), nullable=True),
        sa.Column("raw_updated_at", sa.String(length=64), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_hash", sa.String(length=64), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingest_run_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ingest_run_id"],
            ["ingest_run.id"],
            name=op.f("fk_measurement_revision_ingest_run_id_ingest_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_measurement_revision")),
        sa.UniqueConstraint(
            "mast_id", "row_hash", name=op.f("uq_measurement_revision_mast_id_row_hash")
        ),
    )
    op.create_index(
        "ix_measurement_revision_mast_ts",
        "measurement_revision",
        ["mast_id", "ts_utc"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_measurement_revision_mast_ts", table_name="measurement_revision")
    op.drop_table("measurement_revision")
    op.drop_index("ix_measurement_ts_utc", table_name="measurement")
    op.drop_index(op.f("ix_measurement_last_changed_run_id"), table_name="measurement")
    op.drop_index(op.f("ix_measurement_first_seen_run_id"), table_name="measurement")
    op.drop_table("measurement")
    op.drop_index("ix_master_data_snapshot_entity_id", table_name="master_data_snapshot")
    op.drop_table("master_data_snapshot")
    op.drop_index("ix_ingest_run_status_id", table_name="ingest_run")
    op.drop_index(op.f("ix_ingest_run_started_at"), table_name="ingest_run")
    op.drop_table("ingest_run")
    op.drop_index(op.f("ix_calculation_input_hash"), table_name="calculation")
    op.drop_index(op.f("ix_calculation_computed_at"), table_name="calculation")
    op.drop_table("calculation")
