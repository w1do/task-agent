from __future__ import annotations

from typing import Any

from sqlalchemy import ForeignKey, Integer, event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

DEFAULT_TENANT_ID = 1
DEFAULT_TENANT_SLUG = "default"
DEFAULT_TENANT_NAME = "Default"
TENANT_INFO_KEY = "tenant_id"


class TenantScoped:
    @declared_attr
    def tenant_id(cls) -> Mapped[int]:
        return mapped_column(
            Integer,
            ForeignKey("tenants.id"),
            nullable=False,
            default=DEFAULT_TENANT_ID,
            index=True,
        )


def _session_info(session: Session | AsyncSession) -> dict[str, Any]:
    return session.info


def session_tenant(session: Session | AsyncSession) -> int | None:
    value = _session_info(session).get(TENANT_INFO_KEY)
    return value if isinstance(value, int) else None


def set_session_tenant(session: Session | AsyncSession, tenant_id: int) -> None:
    _session_info(session)[TENANT_INFO_KEY] = tenant_id


def clear_session_tenant(session: Session | AsyncSession) -> None:
    _session_info(session).pop(TENANT_INFO_KEY, None)


@event.listens_for(Session, "do_orm_execute")
def _scope_orm_execute(state: Any) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    tenant_id = state.session.info.get(TENANT_INFO_KEY)
    if not isinstance(tenant_id, int):
        return
    state.statement = state.statement.options(
        with_loader_criteria(
            TenantScoped,
            lambda cls: cls.tenant_id == tenant_id,
            include_aliases=True,
        ),
    )


@event.listens_for(Session, "before_flush")
def _assign_tenant(session: Session, _flush_context: Any, _instances: Any) -> None:
    tenant_id = session.info.get(TENANT_INFO_KEY)
    resolved = tenant_id if isinstance(tenant_id, int) else DEFAULT_TENANT_ID
    for instance in session.new:
        if not isinstance(instance, TenantScoped):
            continue
        if getattr(instance, "tenant_id", None) is None:
            instance.tenant_id = resolved
