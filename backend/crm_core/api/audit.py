from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter

from ..services import access
from ..services import audit as audit_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["audit"])


@router.get("/api/audit")
async def list_audit(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    actor_type: str | None = None,
    actor_id: str | None = None,
    operation: str | None = None,
    result: str | None = None,
    target: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="audit.list")
    rows, total = await audit_service.list_entries(
        session,
        limit=min(max(limit, 1), 200),
        offset=max(offset, 0),
        actor_type=actor_type,
        actor_id=actor_id,
        operation=operation,
        result=result,
        target=target,
        since=since,
        until=until,
    )
    return {
        "items": [audit_service.serialize_entry(row) for row in rows],
        "total": total,
    }
