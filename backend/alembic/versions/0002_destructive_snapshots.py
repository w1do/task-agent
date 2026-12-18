from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_destructive_snapshots"
down_revision: str | None = "0001_core_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("drafts", sa.Column("rollback_version", sa.Integer(), nullable=True))
    op.create_table(
        "data_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=True),
        sa.Column("collection_version_id", sa.Integer(), nullable=True),
        sa.Column("collection_slug", sa.String(length=80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=True),
        sa.Column("operation", sa.String(length=120), nullable=True),
        sa.Column("actor_type", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.String(length=200), nullable=True),
        sa.Column("records", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["collection_id"], ["collections.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["collection_version_id"],
            ["collection_versions.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["draft_id"], ["drafts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_data_snapshots_collection_id", "data_snapshots", ["collection_id"])
    op.create_index(
        "ix_data_snapshots_collection_version_id",
        "data_snapshots",
        ["collection_version_id"],
    )
    op.create_index("ix_data_snapshots_draft_id", "data_snapshots", ["draft_id"])
    op.create_index(
        "ix_data_snapshots_collection_version",
        "data_snapshots",
        ["collection_id", "version"],
    )


def downgrade() -> None:
    op.drop_index("ix_data_snapshots_collection_version", table_name="data_snapshots")
    op.drop_index("ix_data_snapshots_draft_id", table_name="data_snapshots")
    op.drop_index("ix_data_snapshots_collection_version_id", table_name="data_snapshots")
    op.drop_index("ix_data_snapshots_collection_id", table_name="data_snapshots")
    op.drop_table("data_snapshots")
    op.drop_column("drafts", "rollback_version")
