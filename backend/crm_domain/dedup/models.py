from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from crm_core.db import Base
from crm_core.models import JSONValue, utcnow
from crm_core.tenancy import TenantScoped


class MergeHistory(TenantScoped, Base):
    __tablename__ = "crm_merge_history"
    __table_args__ = (
        Index("ix_crm_merge_history_entity", "entity_type", "primary_id"),
        Index("ix_crm_merge_history_duplicate", "entity_type", "duplicate_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    primary_id: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_id: Mapped[int] = mapped_column(Integer, nullable=False)
    field_rules: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    merged_fields: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    moved: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


def register() -> None:
    return None
