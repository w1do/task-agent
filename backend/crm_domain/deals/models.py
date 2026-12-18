from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from crm_core.db import Base
from crm_core.models import JSONValue, TimestampMixin
from crm_core.tenancy import TenantScoped


class Deal(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_deals"
    __table_args__ = (
        Index("ix_crm_deals_tenant_stage", "tenant_id", "stage_id"),
        Index("ix_crm_deals_tenant_pipeline", "tenant_id", "pipeline_id"),
        Index("ix_crm_deals_tenant_contact", "tenant_id", "contact_id"),
        Index("ix_crm_deals_tenant_company", "tenant_id", "company_id"),
        Index("ix_crm_deals_tenant_deleted", "tenant_id", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    pipeline_id: Mapped[int] = mapped_column(
        ForeignKey("crm_pipelines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("crm_stages.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    contact_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_contacts.id", ondelete="SET NULL"),
        index=True,
    )
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_companies.id", ondelete="SET NULL"),
        index=True,
    )
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    amount_minor: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="RUB", nullable=False)
    owner: Mapped[str | None] = mapped_column(String(200), index=True)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False, index=True)
    lost_reason: Mapped[str | None] = mapped_column(Text)
    stage_entered_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    won_at: Mapped[datetime | None] = mapped_column(DateTime)
    lost_at: Mapped[datetime | None] = mapped_column(DateTime)
    tags: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    deleted_by: Mapped[str | None] = mapped_column(String(200))


class DealStageHistory(TenantScoped, Base):
    __tablename__ = "crm_deal_stage_history"
    __table_args__ = (
        Index("ix_crm_deal_stage_history_deal", "deal_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deal_id: Mapped[int] = mapped_column(
        ForeignKey("crm_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pipeline_id: Mapped[int] = mapped_column(
        ForeignKey("crm_pipelines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_stage_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_stages.id", ondelete="SET NULL"),
        nullable=True,
    )
    to_stage_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_stages.id", ondelete="SET NULL"),
        nullable=True,
    )
    from_stage_name: Mapped[str | None] = mapped_column(String(200))
    to_stage_name: Mapped[str | None] = mapped_column(String(200))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    changed_by: Mapped[str | None] = mapped_column(String(200))
    lost_reason: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


def register() -> None:
    return None
