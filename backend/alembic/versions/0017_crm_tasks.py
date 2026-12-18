from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0017_crm_tasks"
down_revision: str | None = "0016_crm_deals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.Column("deal_id", sa.Integer(), sa.ForeignKey("crm_deals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assignee", sa.String(length=200), nullable=True),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_tasks_tenant_id", "crm_tasks", ["tenant_id"])
    op.create_index("ix_crm_tasks_title", "crm_tasks", ["title"])
    op.create_index("ix_crm_tasks_contact_id", "crm_tasks", ["contact_id"])
    op.create_index("ix_crm_tasks_company_id", "crm_tasks", ["company_id"])
    op.create_index("ix_crm_tasks_deal_id", "crm_tasks", ["deal_id"])
    op.create_index("ix_crm_tasks_assignee", "crm_tasks", ["assignee"])
    op.create_index("ix_crm_tasks_due_at", "crm_tasks", ["due_at"])
    op.create_index("ix_crm_tasks_status", "crm_tasks", ["status"])
    op.create_index("ix_crm_tasks_deleted_at", "crm_tasks", ["deleted_at"])
    op.create_index("ix_crm_tasks_tenant_assignee", "crm_tasks", ["tenant_id", "assignee"])
    op.create_index("ix_crm_tasks_tenant_due", "crm_tasks", ["tenant_id", "due_at"])
    op.create_index("ix_crm_tasks_tenant_status", "crm_tasks", ["tenant_id", "status"])
    op.create_index("ix_crm_tasks_tenant_deleted", "crm_tasks", ["tenant_id", "deleted_at"])
    op.create_table(
        "crm_reminders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("crm_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("remind_at", sa.DateTime(), nullable=False),
        sa.Column("channel", sa.String(length=40), nullable=False, server_default="in_app"),
        sa.Column("recipient", sa.String(length=320), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_reminders_tenant_id", "crm_reminders", ["tenant_id"])
    op.create_index("ix_crm_reminders_task_id", "crm_reminders", ["task_id"])
    op.create_index("ix_crm_reminders_remind_at", "crm_reminders", ["remind_at"])
    op.create_index("ix_crm_reminders_status", "crm_reminders", ["status"])
    op.create_index("ix_crm_reminders_task", "crm_reminders", ["task_id", "status"])
    op.create_index("ix_crm_reminders_remind_at_status", "crm_reminders", ["status", "remind_at"])


def downgrade() -> None:
    op.drop_table("crm_reminders")
    op.drop_table("crm_tasks")
