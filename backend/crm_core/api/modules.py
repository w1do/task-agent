from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import access, audit
from ..services import modules as modules_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import ModuleConfirmPayload

router = APIRouter(tags=["modules"], prefix="/api/modules")


@router.get("")
async def list_modules(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="module.list")
    return modules_service.list_payload(ctx.registry)


@router.get("/registrations")
async def list_registrations(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="module.registrations")
    return {"items": await modules_service.registrations_payload(session)}


@router.post("/rescan")
async def rescan_modules(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    confirm: bool = False,
    payload: ModuleConfirmPayload | None = None,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="module.rescan")
    confirmed = confirm or (payload.confirm if payload is not None else False)
    rows = await modules_service.rescan(ctx, session, confirm=confirmed)
    audit.record(
        session,
        actor=principal.actor,
        operation="module.rescan",
        target="modules",
        details={
            "total": len(rows),
            "active": [row.name for row in rows if row.status == "active"],
            "rejected": [row.name for row in rows if row.status != "active"],
            "untrusted_changed": [
                row.name for row in rows if row.status == "untrusted_changed"
            ],
        },
    )
    await session.commit()
    return {
        "rescanned": len(rows),
        "modules": modules_service.list_payload(ctx.registry)["modules"],
    }


@router.post("/{name}/register")
async def register_module(
    name: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    confirm: bool = False,
    payload: ModuleConfirmPayload | None = None,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="module.register", target=f"module:{name}")
    confirmed = confirm or (payload.confirm if payload is not None else False)
    module = await modules_service.register_one(ctx, session, name, confirm=confirmed)
    audit.record(
        session,
        actor=principal.actor,
        operation="module.register",
        target=f"module:{name}",
        details={"version": module.get("version"), "status": module.get("status")},
    )
    await session.commit()
    return module


@router.post("/{name}/trust")
async def trust_module(
    name: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    confirm: bool = False,
    payload: ModuleConfirmPayload | None = None,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="module.trust", target=f"module:{name}")
    confirmed = confirm or (payload.confirm if payload is not None else False)
    module = await modules_service.trust_module(
        ctx,
        session,
        name,
        confirm=confirmed,
        trusted_by=principal.actor_id,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="module.trust",
        target=f"module:{name}",
        details={"sha256": module.get("sha256"), "status": module.get("status")},
    )
    await session.commit()
    return module
