from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from crm_core.db import Base
from crm_core.models import JSONValue, TimestampMixin, utcnow
from crm_core.tenancy import TenantScoped


class Automation(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_automations"
    __table_args__ = (
        Index("ix_crm_automations_tenant_trigger", "tenant_id", "trigger_event", "enabled"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    trigger_event: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(200))


class AutomationRun(TenantScoped, Base):
    __tablename__ = "crm_automation_runs"
    __table_args__ = (
        Index("ix_crm_automation_runs_automation", "automation_id", "id"),
        Index("ix_crm_automation_runs_event", "automation_id", "event_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    automation_id: Mapped[int] = mapped_column(
        ForeignKey("crm_automations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[int | None] = mapped_column(Integer, index=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="success")
    condition_matched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


def register() -> None:
    return None
