from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0014_crm_contacts"
down_revision: str | None = "0013_idempotency"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tenant_column() -> sa.Column:
    return sa.Column(
        "tenant_id",
        sa.Integer(),
        sa.ForeignKey("tenants.id"),
        nullable=False,
        server_default="1",
    )


def upgrade() -> None:
    op.create_table(
        "crm_companies",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant_column(),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=80), nullable=True),
        sa.Column("owner", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("tags", JSON_TYPE, nullable=False),
        sa.Column("custom_fields", JSON_TYPE, nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_companies_tenant_id", "crm_companies", ["tenant_id"])
    op.create_index("ix_crm_companies_name", "crm_companies", ["name"])
    op.create_index("ix_crm_companies_domain", "crm_companies", ["domain"])
    op.create_index("ix_crm_companies_email", "crm_companies", ["email"])
    op.create_index("ix_crm_companies_phone", "crm_companies", ["phone"])
    op.create_index("ix_crm_companies_owner", "crm_companies", ["owner"])
    op.create_index("ix_crm_companies_deleted_at", "crm_companies", ["deleted_at"])
    op.create_index("ix_crm_companies_tenant_name", "crm_companies", ["tenant_id", "name"])
    op.create_index("ix_crm_companies_tenant_deleted", "crm_companies", ["tenant_id", "deleted_at"])
    op.create_table(
        "crm_contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant_column(),
        sa.Column("name", sa.String(length=300), nullable=True),
        sa.Column("first_name", sa.String(length=200), nullable=True),
        sa.Column("last_name", sa.String(length=200), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=80), nullable=True),
        sa.Column("position", sa.String(length=200), nullable=True),
        sa.Column("owner", sa.String(length=200), nullable=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("crm_companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tags", JSON_TYPE, nullable=False),
        sa.Column("custom_fields", JSON_TYPE, nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_contacts_tenant_id", "crm_contacts", ["tenant_id"])
    op.create_index("ix_crm_contacts_name", "crm_contacts", ["name"])
    op.create_index("ix_crm_contacts_email", "crm_contacts", ["email"])
    op.create_index("ix_crm_contacts_phone", "crm_contacts", ["phone"])
    op.create_index("ix_crm_contacts_owner", "crm_contacts", ["owner"])
    op.create_index("ix_crm_contacts_company_id", "crm_contacts", ["company_id"])
    op.create_index("ix_crm_contacts_deleted_at", "crm_contacts", ["deleted_at"])
    op.create_index("ix_crm_contacts_tenant_email", "crm_contacts", ["tenant_id", "email"])
    op.create_index("ix_crm_contacts_tenant_phone", "crm_contacts", ["tenant_id", "phone"])
    op.create_index("ix_crm_contacts_tenant_company", "crm_contacts", ["tenant_id", "company_id"])
    op.create_index("ix_crm_contacts_tenant_deleted", "crm_contacts", ["tenant_id", "deleted_at"])


def downgrade() -> None:
    op.drop_table("crm_contacts")
    op.drop_table("crm_companies")
