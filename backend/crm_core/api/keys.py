from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter

from ..models import utcnow
from ..services import access, api_keys, audit
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import ApiKeyCreatePayload

router = APIRouter(tags=["keys"], prefix="/api/keys")


@router.get("")
async def list_keys(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="key.list")
    rows = await api_keys.list_keys(session)
    return {"items": [api_keys.serialize_key(row) for row in rows], "total": len(rows)}


@router.post("", status_code=201)
async def create_key(
    payload: ApiKeyCreatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="key.create")
    expires_at = (
        utcnow() + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    key, raw_key = await api_keys.create_key(
        session,
        name=payload.name,
        scopes=payload.scopes,
        created_by=principal.actor_id,
        expires_at=expires_at,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="key.create",
        target=f"api_key:{key.id}",
        details={
            "name": key.name,
            "prefix": key.prefix,
            "scopes": list(key.scopes),
            "expires_at": key.expires_at.isoformat() if key.expires_at else None,
        },
    )
    await session.commit()
    await session.refresh(key)
    return {**api_keys.serialize_key(key), "key": raw_key}


@router.delete("/{key_id}")
async def revoke_key(
    key_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(
        ctx,
        principal,
        operation="key.revoke",
        target=f"api_key:{key_id}",
    )
    key = await api_keys.revoke_key(session, key_id)
    audit.record(
        session,
        actor=principal.actor,
        operation="key.revoke",
        target=f"api_key:{key.id}",
        details={"name": key.name, "prefix": key.prefix},
    )
    await session.commit()
    await session.refresh(key)
    return api_keys.serialize_key(key)
