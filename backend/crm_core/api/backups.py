from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from ..errors import CrmError
from ..services import access, audit
from ..services import backup as backup_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import BackupRestorePayload

router = APIRouter(tags=["backups"], prefix="/api/backups")


@router.get("")
async def list_backups(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="backup.list")
    items = [
        item.to_dict()
        for item in await asyncio.to_thread(backup_service.list_backups, ctx.settings)
    ]
    return {"items": items, "total": len(items)}


@router.post("", status_code=201)
async def create_backup(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="backup.create")
    info = await asyncio.to_thread(
        backup_service.create_backup,
        ctx.settings,
        actor=principal.actor,
    )
    return info.to_dict()


@router.post("/{backup_id}/verify")
async def verify_backup(
    backup_id: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(
        ctx,
        principal,
        operation="backup.verify",
        target=f"backup:{backup_id}",
    )
    try:
        result = await asyncio.to_thread(backup_service.verify_backup, ctx.settings, backup_id)
    except CrmError as exc:
        await audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="backup.verify",
            target=f"backup:{backup_id}",
            reason=exc.message,
            details={"code": exc.code, "details": exc.details},
        )
        raise
    audit.record(
        session,
        actor=principal.actor,
        operation="backup.verify",
        target=f"backup:{backup_id}",
        details={"ok": result.get("ok")},
    )
    await session.commit()
    return result


@router.post("/{backup_id}/restore")
async def restore_backup(
    backup_id: str,
    payload: BackupRestorePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(
        ctx,
        principal,
        operation="backup.restore",
        target=f"backup:{backup_id}",
    )
    await session.rollback()
    await session.close()
    try:
        info = await asyncio.to_thread(
            backup_service.restore_backup,
            ctx.settings,
            backup_id,
            confirm=payload.confirm,
            actor=principal.actor,
        )
    except CrmError as exc:
        await audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="backup.restore",
            target=f"backup:{backup_id}",
            reason=exc.message,
            details={"code": exc.code, "details": exc.details},
        )
        raise
    finally:
        await ctx.engine.dispose()
    return info.to_dict()
