from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0023_crm_webhooks"
down_revision: str | None = "0022_crm_dedup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("payload", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_events_tenant_id", "crm_events", ["tenant_id"])
    op.create_index("ix_crm_events_event_type", "crm_events", ["event_type"])
    op.create_index("ix_crm_events_tenant_type", "crm_events", ["tenant_id", "event_type", "id"])
    op.create_table(
        "crm_webhook_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("events", JSON_TYPE, nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_crm_webhook_subscriptions_tenant_id",
        "crm_webhook_subscriptions",
        ["tenant_id"],
    )
    op.create_index(
        "ix_crm_webhook_subscriptions_tenant_enabled",
        "crm_webhook_subscriptions",
        ["tenant_id", "enabled"],
    )
    op.create_table(
        "crm_webhook_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, server_default="1"),
        sa.Column(
            "subscription_id",
            sa.Integer(),
            sa.ForeignKey("crm_webhook_subscriptions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "event_id",
            sa.Integer(),
            sa.ForeignKey("crm_events.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_webhook_deliveries_tenant_id", "crm_webhook_deliveries", ["tenant_id"])
    op.create_index(
        "ix_crm_webhook_deliveries_subscription_id",
        "crm_webhook_deliveries",
        ["subscription_id"],
    )
    op.create_index("ix_crm_webhook_deliveries_event_id", "crm_webhook_deliveries", ["event_id"])
    op.create_index("ix_crm_webhook_deliveries_status", "crm_webhook_deliveries", ["status"])
    op.create_index(
        "ix_crm_webhook_deliveries_subscription",
        "crm_webhook_deliveries",
        ["subscription_id", "id"],
    )
    op.create_index(
        "ix_crm_webhook_deliveries_tenant_status",
        "crm_webhook_deliveries",
        ["tenant_id", "status"],
    )


def downgrade() -> None:
    op.drop_table("crm_webhook_deliveries")
    op.drop_table("crm_webhook_subscriptions")
    op.drop_table("crm_events")
