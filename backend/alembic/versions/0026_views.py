from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0026_views"
down_revision: str | None = "0025_user_locale"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "views",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="table"),
        sa.Column("config", JSON_TYPE, nullable=False),
        sa.Column("owner", sa.String(length=320), nullable=False),
        sa.Column("shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["collections.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_views_tenant_id", "views", ["tenant_id"])
    op.create_index("ix_views_collection_id", "views", ["collection_id"])
    op.create_index("ix_views_owner", "views", ["owner"])
    op.create_index("ix_views_collection_owner", "views", ["collection_id", "owner"])


def downgrade() -> None:
    op.drop_index("ix_views_collection_owner", table_name="views")
    op.drop_index("ix_views_owner", table_name="views")
    op.drop_index("ix_views_collection_id", table_name="views")
    op.drop_index("ix_views_tenant_id", table_name="views")
    op.drop_table("views")
