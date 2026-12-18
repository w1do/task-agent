from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..context import AppContext
from ..errors import Forbidden
from ..security import Principal
from ..services import audit
from ..services import tenants as tenants_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import TenantCreatePayload

router = APIRouter(tags=["tenants"], prefix="/api/tenants")


async def _require_platform_superadmin(
    ctx: AppContext,
    principal: Principal,
    *,
    operation: str,
    target: str | None = None,
) -> None:
    if principal.is_superadmin:
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=target,
        reason="Требуются права супер-администратора платформы",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden("Требуются права супер-администратора платформы")


@router.get("")
async def list_tenants(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await _require_platform_superadmin(ctx, principal, operation="tenant.list")
    rows = await tenants_service.list_tenants(session)
    return {
        "items": [tenants_service.serialize_tenant(row) for row in rows],
        "total": len(rows),
    }


@router.post("", status_code=201)
async def create_tenant(
    payload: TenantCreatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await _require_platform_superadmin(ctx, principal, operation="tenant.create")
    tenant = await tenants_service.create_tenant(session, slug=payload.slug, name=payload.name)
    audit.record(
        session,
        actor=principal.actor,
        operation="tenant.create",
        target=f"tenant:{tenant.slug}",
        details={"slug": tenant.slug, "name": tenant.name},
    )
    await session.commit()
    await session.refresh(tenant)
    return tenants_service.serialize_tenant(tenant)
