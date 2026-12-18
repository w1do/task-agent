"""Unique menu label within a parent.

Revision ID: 0004_menu_integrity
Revises: 0003_record_schema_version
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_menu_integrity"
down_revision: str | None = "0003_record_schema_version"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("menu_items") as batch_op:
        batch_op.create_unique_constraint(
            "uq_menu_items_parent_label",
            ["parent_id", "label"],
        )
    op.create_index(
        "uq_menu_items_root_label",
        "menu_items",
        ["label"],
        unique=True,
        sqlite_where=sa.text("parent_id IS NULL"),
        postgresql_where=sa.text("parent_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_menu_items_root_label", table_name="menu_items")
    with op.batch_alter_table("menu_items") as batch_op:
        batch_op.drop_constraint("uq_menu_items_parent_label", type_="unique")
