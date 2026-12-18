from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0018_crm_timeline"
down_revision: str | None = "0017_crm_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="system"),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("data", JSON_TYPE, nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.String(length=200), nullable=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_activities_tenant_id", "crm_activities", ["tenant_id"])
    op.create_index("ix_crm_activities_entity_type", "crm_activities", ["entity_type"])
    op.create_index("ix_crm_activities_entity_id", "crm_activities", ["entity_id"])
    op.create_index("ix_crm_activities_entity", "crm_activities", ["entity_type", "entity_id", "id"])
    op.create_index(
        "ix_crm_activities_tenant_entity",
        "crm_activities",
        ["tenant_id", "entity_type", "entity_id"],
    )
    op.create_table(
        "crm_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("author", sa.String(length=200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_comments_tenant_id", "crm_comments", ["tenant_id"])
    op.create_index("ix_crm_comments_entity_type", "crm_comments", ["entity_type"])
    op.create_index("ix_crm_comments_entity_id", "crm_comments", ["entity_id"])
    op.create_index("ix_crm_comments_entity", "crm_comments", ["entity_type", "entity_id", "id"])
    op.create_table(
        "crm_mentions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column(
            "comment_id",
            sa.Integer(),
            sa.ForeignKey("crm_comments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("identifier", sa.String(length=320), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_mentions_tenant_id", "crm_mentions", ["tenant_id"])
    op.create_index("ix_crm_mentions_comment_id", "crm_mentions", ["comment_id"])
    op.create_index("ix_crm_mentions_user_id", "crm_mentions", ["user_id"])
    op.create_index("ix_crm_mentions_comment", "crm_mentions", ["comment_id"])
    op.create_index("ix_crm_mentions_user", "crm_mentions", ["user_id"])
    op.create_table(
        "crm_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(length=40), nullable=False, server_default="system"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.String(length=20), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_notifications_tenant_id", "crm_notifications", ["tenant_id"])
    op.create_index("ix_crm_notifications_user_id", "crm_notifications", ["user_id"])
    op.create_index(
        "ix_crm_notifications_recipient",
        "crm_notifications",
        ["tenant_id", "recipient", "read_at"],
    )


def downgrade() -> None:
    op.drop_table("crm_notifications")
    op.drop_table("crm_mentions")
    op.drop_table("crm_comments")
    op.drop_table("crm_activities")
