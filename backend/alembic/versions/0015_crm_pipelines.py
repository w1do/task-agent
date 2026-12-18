from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0015_crm_pipelines"
down_revision: str | None = "0014_crm_contacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_pipelines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("transitions", JSON_TYPE, nullable=False),
        sa.Column("auto_transitions", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_pipelines_tenant_id", "crm_pipelines", ["tenant_id"])
    op.create_index("ix_crm_pipelines_deleted_at", "crm_pipelines", ["deleted_at"])
    op.create_index("ix_crm_pipelines_tenant_deleted", "crm_pipelines", ["tenant_id", "deleted_at"])
    op.create_table(
        "crm_stages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column(
            "pipeline_id",
            sa.Integer(),
            sa.ForeignKey("crm_pipelines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("probability", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("required_fields", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_stages_tenant_id", "crm_stages", ["tenant_id"])
    op.create_index("ix_crm_stages_pipeline_id", "crm_stages", ["pipeline_id"])
    op.create_index("ix_crm_stages_pipeline_order", "crm_stages", ["pipeline_id", "order"])


def downgrade() -> None:
    op.drop_table("crm_stages")
    op.drop_table("crm_pipelines")
