from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0021_crm_import_export"
down_revision: str | None = "0020_crm_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("crm_contacts", sa.Column("external_id", sa.String(length=200), nullable=True))
    op.add_column("crm_companies", sa.Column("external_id", sa.String(length=200), nullable=True))
    op.add_column("crm_deals", sa.Column("external_id", sa.String(length=200), nullable=True))
    op.create_index("ix_crm_contacts_external_id", "crm_contacts", ["external_id"])
    op.create_index("ix_crm_companies_external_id", "crm_companies", ["external_id"])
    op.create_index("ix_crm_deals_external_id", "crm_deals", ["external_id"])
    op.create_table(
        "crm_import_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=300), nullable=True),
        sa.Column("source_data", sa.Text(), nullable=True),
        sa.Column("mapping", JSON_TYPE, nullable=False),
        sa.Column("options", JSON_TYPE, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", JSON_TYPE, nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_import_jobs_tenant_id", "crm_import_jobs", ["tenant_id"])
    op.create_index("ix_crm_import_jobs_status", "crm_import_jobs", ["status"])
    op.create_index("ix_crm_import_jobs_tenant_status", "crm_import_jobs", ["tenant_id", "status"])


def downgrade() -> None:
    op.drop_table("crm_import_jobs")
    op.drop_index("ix_crm_deals_external_id", table_name="crm_deals")
    op.drop_index("ix_crm_companies_external_id", table_name="crm_companies")
    op.drop_index("ix_crm_contacts_external_id", table_name="crm_contacts")
    op.drop_column("crm_deals", "external_id")
    op.drop_column("crm_companies", "external_id")
    op.drop_column("crm_contacts", "external_id")
