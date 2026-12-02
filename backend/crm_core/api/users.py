"""User and permission management endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import access, audit
from ..services import collections as collections_service
from ..services import users as users_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import PermissionPayload, UserCreatePayload

router = APIRouter(tags=["users"], prefix="/api/users")


@router.get("")
def list_users(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    access.require_superadmin(ctx, principal, operation="user.list")
    rows = users_service.list_users(session)
    return {
        "items": [users_service.serialize_user(session, row) for row in rows],
        "total": len(rows),
    }


@router.post("", status_code=201)
def create_user(
    payload: UserCreatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    access.require_superadmin(ctx, principal, operation="user.create")
    user = users_service.create_user(
        session,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        is_superadmin=payload.is_superadmin,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="user.create",
        target=f"user:{user.email}",
        details={"is_superadmin": user.is_superadmin},
    )
    session.commit()
    session.refresh(user)
    return users_service.serialize_user(session, user)


@router.get("/{user_id}")
def get_user(user_id: int, ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    access.require_superadmin(ctx, principal, operation="user.read", target=f"user:{user_id}")
    user = users_service.get_user(session, user_id)
    return users_service.serialize_user(session, user)


@router.put("/{user_id}/permissions")
def set_permission(
    user_id: int,
    payload: PermissionPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    access.require_superadmin(ctx, principal, operation="permission.set", target=f"user:{user_id}")
    user = users_service.get_user(session, user_id)
    collection = collections_service.get_by_slug(session, payload.collection)
    users_service.set_permission(
        session,
        user=user,
        collection=collection,
        can_read=payload.can_read,
        can_write=payload.can_write,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="permission.set",
        target=f"user:{user.email}:collection:{collection.slug}",
        details={"can_read": payload.can_read, "can_write": payload.can_write},
    )
    session.commit()
    session.refresh(user)
    return users_service.serialize_user(session, user)


@router.delete("/{user_id}/permissions/{slug}", status_code=204)
def revoke_permission(
    user_id: int,
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> None:
    access.require_superadmin(ctx, principal, operation="permission.revoke", target=f"user:{user_id}")
    user = users_service.get_user(session, user_id)
    collection = collections_service.get_by_slug(session, slug)
    users_service.revoke_permission(session, user=user, collection=collection)
    audit.record(
        session,
        actor=principal.actor,
        operation="permission.revoke",
        target=f"user:{user.email}:collection:{collection.slug}",
    )
    session.commit()
    return None
