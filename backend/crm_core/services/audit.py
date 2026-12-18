from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..context import AppContext
from ..logging import MASKED_VALUE, SECRET_KEY_MARKERS, _mask_text
from ..models import AuditLog
from ..tenancy import DEFAULT_TENANT_ID, session_tenant, set_session_tenant

SUCCESS = "success"
FAILURE = "failure"


@dataclass(frozen=True)
class Actor:
    actor_type: str
    actor_id: str | None
    tenant_id: int | None = None
    key_id: int | None = None
    legacy_key: bool = False


SYSTEM_ACTOR = Actor(actor_type="system", actor_id=None)


def _is_sensitive_key(key: object) -> bool:
    normalized = str(key).lower()
    return any(marker in normalized for marker in SECRET_KEY_MARKERS)


def mask_sensitive(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: MASKED_VALUE if _is_sensitive_key(key) else mask_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [mask_sensitive(item) for item in value]
    if isinstance(value, tuple):
        return tuple(mask_sensitive(item) for item in value)
    if isinstance(value, str):
        return _mask_text(value)
    return value


def record_diff(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> dict[str, Any]:
    changed = sorted(
        key
        for key in set(before) | set(after)
        if before.get(key) != after.get(key)
    )
    before_diff = {key: before[key] for key in changed if key in before}
    after_diff = {key: after[key] for key in changed if key in after}
    return {
        "before": mask_sensitive(before_diff),
        "after": mask_sensitive(after_diff),
    }


def record(
    session: AsyncSession | Session,
    *,
    actor: Actor,
    operation: str,
    target: str | None = None,
    result: str = SUCCESS,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    merged_details = dict(details) if details is not None else None
    if actor.key_id is not None:
        merged_details = merged_details or {}
        merged_details.setdefault("key_id", actor.key_id)
        merged_details.setdefault("legacy", actor.legacy_key)
    tenant_id = session_tenant(session) or actor.tenant_id or DEFAULT_TENANT_ID
    entry = AuditLog(
        tenant_id=tenant_id,
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
        operation=operation,
        target=target,
        result=result,
        reason=reason,
        details=merged_details,
    )
    session.add(entry)
    return entry


async def record_failure(
    ctx: AppContext,
    *,
    actor: Actor,
    operation: str,
    target: str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    async with ctx.session_factory() as session:
        set_session_tenant(session, actor.tenant_id or DEFAULT_TENANT_ID)
        record(
            session,
            actor=actor,
            operation=operation,
            target=target,
            result=FAILURE,
            reason=reason,
            details=details,
        )
        await session.commit()


def serialize_entry(entry: AuditLog) -> dict[str, Any]:
    return {
        "id": entry.id,
        "ts": entry.ts.isoformat() if entry.ts else None,
        "actor_type": entry.actor_type,
        "actor_id": entry.actor_id,
        "operation": entry.operation,
        "target": entry.target,
        "result": entry.result,
        "reason": entry.reason,
        "details": entry.details,
    }


def _filtered_statement(
    *,
    actor_type: str | None = None,
    actor_id: str | None = None,
    operation: str | None = None,
    result: str | None = None,
    target: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Select[Any]:
    statement = select(AuditLog)
    if actor_type:
        statement = statement.where(AuditLog.actor_type == actor_type)
    if actor_id:
        statement = statement.where(AuditLog.actor_id == actor_id)
    if operation:
        statement = statement.where(AuditLog.operation == operation)
    if result:
        statement = statement.where(AuditLog.result == result)
    if target:
        statement = statement.where(AuditLog.target.like(f"%{target}%"))
    if since:
        statement = statement.where(AuditLog.ts >= since)
    if until:
        statement = statement.where(AuditLog.ts <= until)
    return statement


async def list_entries(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    **filters: Any,
) -> tuple[list[AuditLog], int]:
    statement = _filtered_statement(**filters)
    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = (await session.scalars(
        statement.order_by(AuditLog.ts.desc(), AuditLog.id.desc()).limit(limit).offset(offset),
    )).all()
    return [*rows], int(total)
