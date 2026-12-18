from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0022_crm_dedup"
down_revision: str | None = "0021_crm_import_export"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("crm_contacts", sa.Column("merged_into_id", sa.Integer(), nullable=True))
    op.add_column("crm_companies", sa.Column("merged_into_id", sa.Integer(), nullable=True))
    op.create_index("ix_crm_contacts_merged_into_id", "crm_contacts", ["merged_into_id"])
    op.create_index("ix_crm_companies_merged_into_id", "crm_companies", ["merged_into_id"])
    op.create_table(
        "crm_merge_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("primary_id", sa.Integer(), nullable=False),
        sa.Column("duplicate_id", sa.Integer(), nullable=False),
        sa.Column("field_rules", JSON_TYPE, nullable=False),
        sa.Column("merged_fields", JSON_TYPE, nullable=False),
        sa.Column("moved", JSON_TYPE, nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=True),
        sa.Column("actor_id", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_merge_history_tenant_id", "crm_merge_history", ["tenant_id"])
    op.create_index("ix_crm_merge_history_entity_type", "crm_merge_history", ["entity_type"])
    op.create_index("ix_crm_merge_history_entity", "crm_merge_history", ["entity_type", "primary_id"])
    op.create_index("ix_crm_merge_history_duplicate", "crm_merge_history", ["entity_type", "duplicate_id"])


def downgrade() -> None:
    op.drop_table("crm_merge_history")
    op.drop_index("ix_crm_companies_merged_into_id", table_name="crm_companies")
    op.drop_index("ix_crm_contacts_merged_into_id", table_name="crm_contacts")
    op.drop_column("crm_companies", "merged_into_id")
    op.drop_column("crm_contacts", "merged_into_id")
