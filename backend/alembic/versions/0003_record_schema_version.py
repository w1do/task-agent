"""Record schema_version, multi-collection draft baselines and backfill.

Revision ID: 0003_record_schema_version
Revises: 0002_destructive_snapshots
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_record_schema_version"
down_revision: str | None = "0002_destructive_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "records",
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("drafts", sa.Column("base_versions", JSON_TYPE, nullable=True))
    op.execute(
        sa.text(
            "UPDATE records SET schema_version = COALESCE("
            "(SELECT collections.schema_version FROM collections "
            "WHERE collections.id = records.collection_id), 1)",
        ),
    )


def downgrade() -> None:
    op.drop_column("drafts", "base_versions")
    op.drop_column("records", "schema_version")
