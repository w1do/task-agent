"""Soft delete fields and record version history.

Revision ID: 0005_relations_soft_delete
Revises: 0004_menu_integrity
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_relations_soft_delete"
down_revision: str | None = "0004_menu_integrity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("records", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.add_column("records", sa.Column("deleted_by", sa.String(length=200), nullable=True))
    op.create_table(
        "record_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=40), nullable=False),
        sa.Column("data_before", JSON_TYPE, nullable=True),
        sa.Column("data_after", JSON_TYPE, nullable=True),
        sa.Column("actor_type", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["record_id"], ["records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_id"], ["collections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("record_id", "version", name="uq_record_versions_record_version"),
    )
    op.create_index("ix_record_versions_record_id", "record_versions", ["record_id"])
    op.create_index("ix_record_versions_collection_id", "record_versions", ["collection_id"])
    op.create_index(
        "ix_record_versions_record_version",
        "record_versions",
        ["record_id", "version"],
    )


def downgrade() -> None:
    op.drop_index("ix_record_versions_record_version", table_name="record_versions")
    op.drop_index("ix_record_versions_collection_id", table_name="record_versions")
    op.drop_index("ix_record_versions_record_id", table_name="record_versions")
    op.drop_table("record_versions")
    op.drop_column("records", "deleted_by")
    op.drop_column("records", "deleted_at")
