"""Append-only audit journal."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..models import AuditLog

SUCCESS = "success"
FAILURE = "failure"


@dataclass(frozen=True)
class Actor:
    actor_type: str
    actor_id: str | None


SYSTEM_ACTOR = Actor(actor_type="system", actor_id=None)


def record(
    session: Session,
    *,
    actor: Actor,
    operation: str,
    target: str | None = None,
    result: str = SUCCESS,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
        operation=operation,
        target=target,
        result=result,
        reason=reason,
        details=details,
    )
    session.add(entry)
    return entry


def record_failure(
    ctx: AppContext,
    *,
    actor: Actor,
    operation: str,
    target: str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Persist a refusal in an independent transaction so rollbacks cannot erase it."""
    with ctx.session_factory() as session:
        record(
            session,
            actor=actor,
            operation=operation,
            target=target,
            result=FAILURE,
            reason=reason,
            details=details,
        )
        session.commit()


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
) -> Select[tuple[AuditLog]]:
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


def list_entries(
    session: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    **filters: Any,
) -> tuple[list[AuditLog], int]:
    statement = _filtered_statement(**filters)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.scalars(
        statement.order_by(AuditLog.ts.desc(), AuditLog.id.desc()).limit(limit).offset(offset),
    ).all()
    return list(rows), int(total)
