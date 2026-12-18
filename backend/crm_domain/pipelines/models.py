from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from crm_core.db import Base
from crm_core.models import JSONValue, TimestampMixin
from crm_core.tenancy import TenantScoped


class Pipeline(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_pipelines"
    __table_args__ = (
        Index("ix_crm_pipelines_tenant_deleted", "tenant_id", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    transitions: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)
    auto_transitions: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    deleted_by: Mapped[str | None] = mapped_column(String(200))

    stages: Mapped[list[Stage]] = relationship(
        back_populates="pipeline",
        cascade="all, delete-orphan",
        order_by="Stage.order",
        lazy="selectin",
    )


class Stage(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_stages"
    __table_args__ = (
        Index("ix_crm_stages_pipeline_order", "pipeline_id", "order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pipeline_id: Mapped[int] = mapped_column(
        ForeignKey("crm_pipelines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="open", nullable=False)
    probability: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    required_fields: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)

    pipeline: Mapped[Pipeline] = relationship(back_populates="stages")


def register() -> None:
    return None
