from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from crm_core.db import Base
from crm_core.models import JSONValue, TimestampMixin
from crm_core.tenancy import TenantScoped


class Company(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_companies"
    __table_args__ = (
        Index("ix_crm_companies_tenant_name", "tenant_id", "name"),
        Index("ix_crm_companies_tenant_deleted", "tenant_id", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    domain: Mapped[str | None] = mapped_column(String(255), index=True)
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    phone: Mapped[str | None] = mapped_column(String(80), index=True)
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    owner: Mapped[str | None] = mapped_column(String(200), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    deleted_by: Mapped[str | None] = mapped_column(String(200))
    merged_into_id: Mapped[int | None] = mapped_column(Integer, index=True)


class Contact(TenantScoped, TimestampMixin, Base):
    __tablename__ = "crm_contacts"
    __table_args__ = (
        Index("ix_crm_contacts_tenant_email", "tenant_id", "email"),
        Index("ix_crm_contacts_tenant_phone", "tenant_id", "phone"),
        Index("ix_crm_contacts_tenant_company", "tenant_id", "company_id"),
        Index("ix_crm_contacts_tenant_deleted", "tenant_id", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str | None] = mapped_column(String(300), index=True)
    first_name: Mapped[str | None] = mapped_column(String(200))
    last_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    phone: Mapped[str | None] = mapped_column(String(80), index=True)
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    position: Mapped[str | None] = mapped_column(String(200))
    owner: Mapped[str | None] = mapped_column(String(200), index=True)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_companies.id", ondelete="SET NULL"),
        index=True,
    )
    tags: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    deleted_by: Mapped[str | None] = mapped_column(String(200))
    merged_into_id: Mapped[int | None] = mapped_column(Integer, index=True)


def register() -> None:
    return None
