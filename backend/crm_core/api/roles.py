from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import access, audit
from ..services import roles as roles_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import RolePayload

router = APIRouter(tags=["roles"], prefix="/api/roles")


@router.get("")
async def list_roles(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="role.list")
    rows = await roles_service.list_roles(session)
    return {"items": [roles_service.serialize_role(row) for row in rows], "total": len(rows)}


@router.post("", status_code=201)
async def create_role(
    payload: RolePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="role.create")
    role = await roles_service.create_role(
        session,
        name=payload.name,
        description=payload.description,
        permissions=payload.permissions,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="role.create",
        target=f"role:{role.name}",
    )
    await session.commit()
    await session.refresh(role)
    return roles_service.serialize_role(role)


@router.get("/{role_id}")
async def get_role(
    role_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="role.read", target=f"role:{role_id}")
    role = await roles_service.get_role(session, role_id)
    return roles_service.serialize_role(role)


@router.put("/{role_id}")
async def update_role(
    role_id: int,
    payload: RolePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="role.update", target=f"role:{role_id}")
    role = await roles_service.get_role(session, role_id)
    await roles_service.update_role(
        session,
        role,
        name=payload.name,
        description=payload.description,
        permissions=payload.permissions,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="role.update",
        target=f"role:{role.name}",
    )
    await session.commit()
    await session.refresh(role)
    return roles_service.serialize_role(role)


@router.delete("/{role_id}", status_code=204)
async def delete_role(
    role_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> None:
    await access.require_superadmin(ctx, principal, operation="role.delete", target=f"role:{role_id}")
    role = await roles_service.get_role(session, role_id)
    name = role.name
    await roles_service.delete_role(session, role)
    audit.record(
        session,
        actor=principal.actor,
        operation="role.delete",
        target=f"role:{name}",
    )
    await session.commit()
    return None
