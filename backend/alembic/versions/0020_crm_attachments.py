from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020_crm_attachments"
down_revision: str | None = "0019_task_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=300), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_crm_attachments_tenant_id", "crm_attachments", ["tenant_id"])
    op.create_index("ix_crm_attachments_entity_type", "crm_attachments", ["entity_type"])
    op.create_index("ix_crm_attachments_entity_id", "crm_attachments", ["entity_id"])
    op.create_index("ix_crm_attachments_entity", "crm_attachments", ["entity_type", "entity_id", "id"])
    op.create_index(
        "ix_crm_attachments_tenant_entity",
        "crm_attachments",
        ["tenant_id", "entity_type", "entity_id"],
    )


def downgrade() -> None:
    op.drop_table("crm_attachments")
