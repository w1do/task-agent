"""Field module registry endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import access, audit
from ..services import modules as modules_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["modules"], prefix="/api/modules")


@router.get("")
def list_modules(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    access.require_superadmin(ctx, principal, operation="module.list")
    return modules_service.list_payload(ctx.registry)


@router.get("/registrations")
def list_registrations(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    access.require_superadmin(ctx, principal, operation="module.registrations")
    return {"items": modules_service.registrations_payload(session)}


@router.post("/rescan")
def rescan_modules(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    access.require_superadmin(ctx, principal, operation="module.rescan")
    rows = modules_service.rescan(ctx, session)
    audit.record(
        session,
        actor=principal.actor,
        operation="module.rescan",
        target="modules",
        details={
            "total": len(rows),
            "active": [row.name for row in rows if row.status == "active"],
            "rejected": [row.name for row in rows if row.status != "active"],
        },
    )
    session.commit()
    return {
        "rescanned": len(rows),
        "modules": modules_service.list_payload(ctx.registry)["modules"],
    }


@router.post("/{name}/register")
def register_module(
    name: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    access.require_superadmin(ctx, principal, operation="module.register", target=f"module:{name}")
    module = modules_service.register_one(ctx, session, name)
    audit.record(
        session,
        actor=principal.actor,
        operation="module.register",
        target=f"module:{name}",
        details={"version": module.get("version"), "status": module.get("status")},
    )
    session.commit()
    return module
