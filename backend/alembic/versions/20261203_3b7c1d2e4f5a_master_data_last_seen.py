"""Track when each master data snapshot was last served by the source.

The current master data of an entity is the snapshot seen most recently, so that an
upstream rollback (v50 -> v49) reuses the existing v49 row instead of violating the
unique key.

Revision ID: 3b7c1d2e4f5a
Revises: 9ed788e5e422
Create Date: 2026-12-03 10:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3b7c1d2e4f5a"
down_revision: str | Sequence[str] | None = "9ed788e5e422"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "master_data_snapshot",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "master_data_snapshot", sa.Column("last_seen_run_id", sa.Integer(), nullable=True)
    )
    op.execute(
        "UPDATE master_data_snapshot"
        " SET last_seen_at = fetched_at, last_seen_run_id = ingest_run_id"
    )
    op.create_index(
        "ix_master_data_snapshot_entity_last_seen",
        "master_data_snapshot",
        ["entity", "last_seen_run_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_master_data_snapshot_entity_last_seen", table_name="master_data_snapshot")
    op.drop_column("master_data_snapshot", "last_seen_run_id")
    op.drop_column("master_data_snapshot", "last_seen_at")
