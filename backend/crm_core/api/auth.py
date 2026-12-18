from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import CrmError, Forbidden, TooManyAttempts, Unauthorized
from ..models import Tenant
from ..services import audit
from ..services import auth as auth_service
from ..services import tenants as tenants_service
from ..services import users as users_service
from ..tenancy import set_session_tenant
from .deps import Ctx, PrincipalDep, SessionDep, requested_tenant_slug
from .schemas import (
    LoginRequest,
    LogoutRequest,
    PasswordChangeRequest,
    PasswordResetRequest,
    RefreshRequest,
)

router = APIRouter(tags=["auth"])


@router.post("/api/auth/login")
async def login(
    payload: LoginRequest,
    request: Request,
    ctx: Ctx,
    session: SessionDep,
) -> dict[str, Any]:
    email = payload.email.strip().lower()
    tenant = await _login_tenant(request, session)
    set_session_tenant(session, tenant.id)
    try:
        user = await auth_service.authenticate(session, ctx.settings, email, payload.password)
    except (Unauthorized, TooManyAttempts) as exc:
        await audit.record_failure(
            ctx,
            actor=audit.Actor(actor_type="user", actor_id=email, tenant_id=tenant.id),
            operation="auth.login",
            target="auth",
            reason=exc.message,
            details={"code": exc.code},
        )
        raise
    token, ttl, refresh_token, refresh_ttl = await auth_service.create_session_tokens(
        session,
        ctx.settings,
        user,
    )
    audit.record(
        session,
        actor=audit.Actor(actor_type="user", actor_id=user.email, tenant_id=user.tenant_id),
        operation="auth.login",
        target=f"user:{user.email}",
    )
    await session.commit()
    return {
        "access_token": token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": ttl,
        "refresh_expires_in": refresh_ttl,
        "user": await users_service.serialize_user(session, user),
    }


async def _login_tenant(request: Request, session: AsyncSession) -> Tenant:
    slug = requested_tenant_slug(request)
    if slug is not None:
        return await tenants_service.get_by_slug(session, slug)
    return await tenants_service.ensure_default_tenant(session)


async def _header_tenant_id(request: Request, session: AsyncSession) -> int | None:
    slug = requested_tenant_slug(request)
    if slug is None:
        return None
    try:
        tenant = await tenants_service.get_by_slug(session, slug)
    except CrmError:
        return None
    return tenant.id


@router.post("/api/auth/refresh")
async def refresh(
    payload: RefreshRequest,
    request: Request,
    ctx: Ctx,
    session: SessionDep,
) -> dict[str, Any]:
    try:
        user, token, ttl, refresh_token, refresh_ttl = await auth_service.refresh_tokens(
            session,
            ctx.settings,
            payload.refresh_token,
        )
    except CrmError as exc:
        tenant_id = await _header_tenant_id(request, session)
        await audit.record_failure(
            ctx,
            actor=audit.Actor(actor_type="user", actor_id="unknown", tenant_id=tenant_id),
            operation="auth.refresh",
            target="auth",
            reason=exc.message,
            details={"code": exc.code, **exc.details},
        )
        raise
    audit.record(
        session,
        actor=audit.Actor(actor_type="user", actor_id=user.email, tenant_id=user.tenant_id),
        operation="auth.refresh",
        target=f"user:{user.email}",
    )
    await session.commit()
    return {
        "access_token": token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": ttl,
        "refresh_expires_in": refresh_ttl,
        "user": await users_service.serialize_user(session, user),
    }


@router.post("/api/auth/logout")
async def logout(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: LogoutRequest | None = None,
) -> dict[str, Any]:
    if principal.user_id is not None:
        await auth_service.logout(
            session,
            principal.user_id,
            refresh_token=payload.refresh_token if payload is not None else None,
        )
        audit.record(
            session,
            actor=principal.actor,
            operation="auth.logout",
            target=f"user:{principal.email}",
        )
        await session.commit()
    return {"logged_out": True}


@router.post("/api/auth/password")
async def change_password(
    payload: PasswordChangeRequest,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    if principal.user_id is None:
        raise Forbidden("Смена пароля доступна только пользователю")
    user = await users_service.get_user(session, principal.user_id)
    await auth_service.change_password(
        session,
        ctx.settings,
        user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="auth.password_change",
        target=f"user:{user.email}",
    )
    await session.commit()
    return {"password_changed": True}


@router.post("/api/auth/reset-password")
@router.post("/api/auth/password/reset")
async def reset_password(
    payload: PasswordResetRequest,
    request: Request,
    ctx: Ctx,
    session: SessionDep,
) -> dict[str, Any]:
    try:
        user = await auth_service.reset_password_with_token(
            session,
            ctx.settings,
            token=payload.token,
            new_password=payload.new_password,
        )
    except CrmError as exc:
        tenant_id = await _header_tenant_id(request, session)
        await audit.record_failure(
            ctx,
            actor=audit.Actor(actor_type="user", actor_id="unknown", tenant_id=tenant_id),
            operation="auth.password_reset",
            target="auth",
            reason=exc.message,
            details={"code": exc.code},
        )
        raise
    audit.record(
        session,
        actor=audit.Actor(actor_type="user", actor_id=user.email, tenant_id=user.tenant_id),
        operation="auth.password_reset",
        target=f"user:{user.email}",
    )
    await session.commit()
    return {"password_reset": True}


@router.get("/api/auth/me")
async def me(principal: PrincipalDep) -> dict[str, Any]:
    return {
        "actor_type": principal.actor_type,
        "actor_id": principal.actor_id,
        "is_superadmin": principal.is_superadmin,
        "user_id": principal.user_id,
        "email": principal.email,
        "display_name": principal.display_name,
        "scopes": sorted(principal.scopes) if principal.scopes is not None else None,
        "key_id": principal.key_id,
        "legacy_key": principal.legacy_key,
    }
