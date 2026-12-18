from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..errors import ValidationError
from ..services import access, audit
from ..services import auth as auth_service
from ..services import collections as collections_service
from ..services import roles as roles_service
from ..services import users as users_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import PermissionPayload, UserCreatePayload, UserLocalePayload, UserRolesPayload

router = APIRouter(tags=["users"], prefix="/api/users")


@router.get("")
async def list_users(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.list")
    rows = await users_service.list_users(session)
    return {
        "items": [await users_service.serialize_user(session, row) for row in rows],
        "total": len(rows),
    }


@router.post("", status_code=201)
async def create_user(
    payload: UserCreatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.create")
    user = await users_service.create_user(
        session,
        ctx.settings,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        is_superadmin=payload.is_superadmin,
        locale=payload.locale,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="user.create",
        target=f"user:{user.email}",
        details={"is_superadmin": user.is_superadmin},
    )
    await session.commit()
    await session.refresh(user)
    fresh = await users_service.get_user(session, user.id)
    return await users_service.serialize_user(session, fresh)


@router.get("/{user_id}")
async def get_user(user_id: int, ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.read", target=f"user:{user_id}")
    user = await users_service.get_user(session, user_id)
    return await users_service.serialize_user(session, user)


@router.put("/{user_id}/permissions")
async def set_permission(
    user_id: int,
    payload: PermissionPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="permission.set", target=f"user:{user_id}")
    user = await users_service.get_user(session, user_id)
    collection = await collections_service.get_by_slug(session, payload.collection)
    update_field_rights = bool(
        {"field_read_allow", "field_read_deny", "field_write_allow", "field_write_deny", "row_rules"}
        & payload.model_fields_set,
    )
    await users_service.set_permission(
        session,
        user=user,
        collection=collection,
        can_read=payload.can_read,
        can_write=payload.can_write,
        field_read_allow=payload.field_read_allow,
        field_read_deny=payload.field_read_deny,
        field_write_allow=payload.field_write_allow,
        field_write_deny=payload.field_write_deny,
        row_rules=payload.row_rules,
        update_field_rights=update_field_rights,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="permission.set",
        target=f"user:{user.email}:collection:{collection.slug}",
        details={
            "can_read": payload.can_read,
            "can_write": payload.can_write,
            "field_rights_updated": update_field_rights,
        },
    )
    await session.commit()
    await session.refresh(user)
    return await users_service.serialize_user(session, user)


@router.delete("/{user_id}/permissions/{slug}", status_code=204)
async def revoke_permission(
    user_id: int,
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> None:
    await access.require_superadmin(ctx, principal, operation="permission.revoke", target=f"user:{user_id}")
    user = await users_service.get_user(session, user_id)
    collection = await collections_service.get_by_slug(session, slug)
    await users_service.revoke_permission(session, user=user, collection=collection)
    audit.record(
        session,
        actor=principal.actor,
        operation="permission.revoke",
        target=f"user:{user.email}:collection:{collection.slug}",
    )
    await session.commit()
    return None


@router.put("/{user_id}/roles")
async def set_user_roles(
    user_id: int,
    payload: UserRolesPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.roles.set", target=f"user:{user_id}")
    user = await users_service.get_user(session, user_id)
    roles = await users_service.set_user_roles(session, user, payload.role_ids)
    audit.record(
        session,
        actor=principal.actor,
        operation="user.roles.set",
        target=f"user:{user.email}",
        details={"role_ids": [role.id for role in roles]},
    )
    await session.commit()
    session.expire_all()
    refreshed = await users_service.get_user(session, user_id)
    return await users_service.serialize_user(session, refreshed)


@router.post("/{user_id}/reset-password")
async def reset_user_password(
    user_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(
        ctx,
        principal,
        operation="user.password_reset",
        target=f"user:{user_id}",
    )
    user = await users_service.get_user(session, user_id)
    token, ttl = await auth_service.create_password_reset_token(session, ctx.settings, user)
    audit.record(
        session,
        actor=principal.actor,
        operation="user.password_reset",
        target=f"user:{user.email}",
        details={"expires_in": ttl},
    )
    await session.commit()
    return {"token": token, "expires_in": ttl, "user_id": user.id}


@router.get("/{user_id}/roles")
async def list_user_roles(
    user_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.roles.list", target=f"user:{user_id}")
    await users_service.get_user(session, user_id)
    roles = await users_service.list_user_roles(session, user_id)
    return {"items": [roles_service.serialize_role(role) for role in roles], "total": len(roles)}


@router.post("/{user_id}/roles/{role_id}")
async def add_user_role(
    user_id: int,
    role_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(
        ctx,
        principal,
        operation="user.role.add",
        target=f"user:{user_id}",
    )
    user = await users_service.get_user(session, user_id)
    current = await users_service.list_user_roles(session, user_id)
    await users_service.set_user_roles(
        session,
        user,
        [role.id for role in current] + [role_id],
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="user.role.add",
        target=f"user:{user.email}",
        details={"role_id": role_id},
    )
    await session.commit()
    session.expire_all()
    refreshed = await users_service.get_user(session, user_id)
    return await users_service.serialize_user(session, refreshed)


@router.delete("/{user_id}/roles/{role_id}", status_code=204)
async def remove_user_role(
    user_id: int,
    role_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> None:
    await access.require_superadmin(
        ctx,
        principal,
        operation="user.role.remove",
        target=f"user:{user_id}",
    )
    user = await users_service.get_user(session, user_id)
    current = await users_service.list_user_roles(session, user_id)
    await users_service.set_user_roles(
        session,
        user,
        [role.id for role in current if role.id != role_id],
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="user.role.remove",
        target=f"user:{user.email}",
        details={"role_id": role_id},
    )
    await session.commit()
    return None


@router.put("/{user_id}/locale")
async def set_user_locale(
    user_id: int,
    payload: UserLocalePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="user.locale", target=f"user:{user_id}")
    from ..i18n import normalize_locale

    user = await users_service.get_user(session, user_id)
    resolved = None if payload.locale is None else normalize_locale(ctx.settings, payload.locale)
    if payload.locale is not None and resolved is None:
        raise ValidationError(
            "Недопустимая локаль пользователя",
            details={"locale": payload.locale, "available": sorted(ctx.settings.locales)},
        )
    user.locale = resolved
    audit.record(
        session,
        actor=principal.actor,
        operation="user.locale",
        target=f"user:{user.email}",
        details={"locale": resolved},
    )
    await session.commit()
    await session.refresh(user)
    fresh = await users_service.get_user(session, user.id)
    return await users_service.serialize_user(session, fresh)
