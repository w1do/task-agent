from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0016_crm_deals"
down_revision: str | None = "0015_crm_pipelines"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_deals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "pipeline_id",
            sa.Integer(),
            sa.ForeignKey("crm_pipelines.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "stage_id",
            sa.Integer(),
            sa.ForeignKey("crm_stages.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            sa.Integer(),
            sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("crm_companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("amount_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="RUB"),
        sa.Column("owner", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("lost_reason", sa.Text(), nullable=True),
        sa.Column("stage_entered_at", sa.DateTime(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("won_at", sa.DateTime(), nullable=True),
        sa.Column("lost_at", sa.DateTime(), nullable=True),
        sa.Column("tags", JSON_TYPE, nullable=False),
        sa.Column("custom_fields", JSON_TYPE, nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_deals_tenant_id", "crm_deals", ["tenant_id"])
    op.create_index("ix_crm_deals_title", "crm_deals", ["title"])
    op.create_index("ix_crm_deals_pipeline_id", "crm_deals", ["pipeline_id"])
    op.create_index("ix_crm_deals_stage_id", "crm_deals", ["stage_id"])
    op.create_index("ix_crm_deals_contact_id", "crm_deals", ["contact_id"])
    op.create_index("ix_crm_deals_company_id", "crm_deals", ["company_id"])
    op.create_index("ix_crm_deals_owner", "crm_deals", ["owner"])
    op.create_index("ix_crm_deals_status", "crm_deals", ["status"])
    op.create_index("ix_crm_deals_deleted_at", "crm_deals", ["deleted_at"])
    op.create_index("ix_crm_deals_tenant_stage", "crm_deals", ["tenant_id", "stage_id"])
    op.create_index("ix_crm_deals_tenant_pipeline", "crm_deals", ["tenant_id", "pipeline_id"])
    op.create_index("ix_crm_deals_tenant_contact", "crm_deals", ["tenant_id", "contact_id"])
    op.create_index("ix_crm_deals_tenant_company", "crm_deals", ["tenant_id", "company_id"])
    op.create_index("ix_crm_deals_tenant_deleted", "crm_deals", ["tenant_id", "deleted_at"])
    op.create_table(
        "crm_deal_stage_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("deal_id", sa.Integer(), sa.ForeignKey("crm_deals.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "pipeline_id",
            sa.Integer(),
            sa.ForeignKey("crm_pipelines.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "from_stage_id",
            sa.Integer(),
            sa.ForeignKey("crm_stages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "to_stage_id",
            sa.Integer(),
            sa.ForeignKey("crm_stages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("from_stage_name", sa.String(length=200), nullable=True),
        sa.Column("to_stage_name", sa.String(length=200), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("changed_by", sa.String(length=200), nullable=True),
        sa.Column("lost_reason", sa.Text(), nullable=True),
        sa.Column("changed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_deal_stage_history_tenant_id", "crm_deal_stage_history", ["tenant_id"])
    op.create_index("ix_crm_deal_stage_history_deal_id", "crm_deal_stage_history", ["deal_id"])
    op.create_index("ix_crm_deal_stage_history_pipeline_id", "crm_deal_stage_history", ["pipeline_id"])
    op.create_index("ix_crm_deal_stage_history_changed_at", "crm_deal_stage_history", ["changed_at"])
    op.create_index("ix_crm_deal_stage_history_deal", "crm_deal_stage_history", ["deal_id", "id"])


def downgrade() -> None:
    op.drop_table("crm_deal_stage_history")
    op.drop_table("crm_deals")
