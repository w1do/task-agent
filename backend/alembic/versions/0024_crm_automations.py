from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0024_crm_automations"
down_revision: str | None = "0023_crm_webhooks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_automations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("trigger_event", sa.String(length=120), nullable=False),
        sa.Column("conditions", JSON_TYPE, nullable=False),
        sa.Column("actions", JSON_TYPE, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_automations_tenant_id", "crm_automations", ["tenant_id"])
    op.create_index("ix_crm_automations_trigger_event", "crm_automations", ["trigger_event"])
    op.create_index(
        "ix_crm_automations_tenant_trigger",
        "crm_automations",
        ["tenant_id", "trigger_event", "enabled"],
    )
    op.create_table(
        "crm_automation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column(
            "automation_id",
            sa.Integer(),
            sa.ForeignKey("crm_automations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
        sa.Column("condition_matched", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("result", JSON_TYPE, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_automation_runs_tenant_id", "crm_automation_runs", ["tenant_id"])
    op.create_index("ix_crm_automation_runs_automation_id", "crm_automation_runs", ["automation_id"])
    op.create_index("ix_crm_automation_runs_event_id", "crm_automation_runs", ["event_id"])
    op.create_index("ix_crm_automation_runs_automation", "crm_automation_runs", ["automation_id", "id"])
    op.create_index(
        "ix_crm_automation_runs_event",
        "crm_automation_runs",
        ["automation_id", "event_id"],
    )


def downgrade() -> None:
    op.drop_table("crm_automation_runs")
    op.drop_table("crm_automations")
