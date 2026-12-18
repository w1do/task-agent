from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import Forbidden, ForbiddenScope, Unauthorized
from ..http_security import sanitize_header_value
from ..models import ApiKey, Tenant, User, utcnow
from ..security import Principal, decode_access_token
from ..services import access, api_keys
from ..services import audit as audit_service
from ..services import auth as auth_service
from ..services import tenants as tenants_service
from ..tenancy import set_session_tenant

AGENT_KEY_HEADER = "X-CRM-Agent-Key"
API_KEY_HEADER = "X-API-Key"
TENANT_HEADER = "X-Tenant"


def get_ctx(request: Request) -> AppContext:
    return cast(AppContext, request.app.state.ctx)


async def get_session(ctx: Annotated[AppContext, Depends(get_ctx)]) -> AsyncIterator[AsyncSession]:
    session = ctx.session_factory()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


def _key_principal(key: ApiKey) -> Principal:
    return Principal(
        actor_type="agent",
        actor_id="agent",
        is_superadmin=False,
        tenant_id=key.tenant_id,
        scopes=frozenset(key.scopes or []),
        key_id=key.id,
        legacy_key=key.legacy,
    )


async def _reject_key(
    ctx: AppContext,
    session: AsyncSession,
    key: ApiKey,
    reason: str,
) -> None:
    actor = audit_service.Actor(
        actor_type="agent",
        actor_id="agent",
        key_id=key.id,
        legacy_key=key.legacy,
    )
    await audit_service.record_failure(
        ctx,
        actor=actor,
        operation="auth.agent_key",
        target=f"api_key:{key.id}",
        reason=reason,
        details={"code": "UNAUTHORIZED", "key_id": key.id, "legacy": key.legacy},
    )
    raise Unauthorized(reason, details={"key_id": key.id})


async def _resolve_api_key(
    ctx: AppContext,
    session: AsyncSession,
    raw_key: str,
) -> Principal:
    key = await api_keys.find_by_raw(session, raw_key)
    if key is None:
        await audit_service.record_failure(
            ctx,
            actor=audit_service.Actor(actor_type="agent", actor_id="agent"),
            operation="auth.agent_key",
            target="api_key:unknown",
            reason="Неизвестный ключ агента",
            details={"code": "UNAUTHORIZED"},
        )
        raise Unauthorized("Неверный ключ агента", details={"headers": [AGENT_KEY_HEADER, API_KEY_HEADER]})
    now = utcnow()
    if key.revoked_at is not None:
        await _reject_key(ctx, session, key, "Ключ агента отозван")
    if key.expires_at is not None and key.expires_at <= now:
        await _reject_key(ctx, session, key, "Ключ агента истёк")
    key.last_used_at = now
    await session.commit()
    return _key_principal(key)


async def get_principal(
    request: Request,
    ctx: Annotated[AppContext, Depends(get_ctx)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Principal:
    agent_key = request.headers.get(AGENT_KEY_HEADER) or request.headers.get(API_KEY_HEADER)
    principal: Principal | None = None
    if agent_key:
        principal = await _resolve_api_key(ctx, session, agent_key.strip())
    else:
        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise Unauthorized(
                "Требуется JWT-токен или ключ агента",
                details={"headers": ["Authorization", AGENT_KEY_HEADER, API_KEY_HEADER]},
            )
        raw_token = token.strip()
        try:
            payload = decode_access_token(ctx.settings, raw_token)
            principal = await _user_principal(session, payload)
        except Unauthorized:
            key = await api_keys.find_by_raw(session, raw_token)
            if key is None:
                raise
            now = utcnow()
            if key.revoked_at is not None:
                await _reject_key(ctx, session, key, "Ключ агента отозван")
            if key.expires_at is not None and key.expires_at <= now:
                await _reject_key(ctx, session, key, "Ключ агента истёк")
            key.last_used_at = now
            await session.commit()
            principal = _key_principal(key)
    if principal is None:
        raise Unauthorized("Требуется аутентификация")
    request.state.user_locale = principal.locale
    principal = await _apply_tenant_select(request, ctx, session, principal)
    set_session_tenant(session, principal.tenant_id)
    try:
        access.require_request_scope(principal, request)
    except ForbiddenScope as exc:
        await audit_service.record_failure(
            ctx,
            actor=principal.actor,
            operation="auth.scope",
            target=request.url.path,
            reason=exc.message,
            details={"code": exc.code, **exc.details},
        )
        raise
    return principal


def requested_tenant_slug(request: Request) -> str | None:
    raw = request.headers.get(TENANT_HEADER)
    if raw is None:
        return None
    slug = sanitize_header_value(raw, max_length=80).lower()
    return slug or None


async def resolve_login_tenant(
    request: Request,
    session: AsyncSession,
) -> Tenant:
    slug = requested_tenant_slug(request)
    if slug is not None:
        return await tenants_service.get_by_slug(session, slug)
    return await tenants_service.ensure_default_tenant(session)


async def _apply_tenant_select(
    request: Request,
    ctx: AppContext,
    session: AsyncSession,
    principal: Principal,
) -> Principal:
    slug = requested_tenant_slug(request)
    if slug is None:
        return principal
    target = await tenants_service.get_by_slug(session, slug)
    if target.id == principal.tenant_id:
        return principal
    if principal.actor_type == "user" and principal.is_superadmin:
        return replace(principal, tenant_id=target.id)
    await audit_service.record_failure(
        ctx,
        actor=principal.actor,
        operation="auth.tenant",
        target=f"tenant:{slug}",
        reason="Доступ к чужому тенанту запрещён",
        details={"code": "FORBIDDEN", "tenant": slug},
    )
    raise Forbidden(
        "Доступ к чужому тенанту запрещён",
        details={"tenant": slug},
    )


async def _user_principal(session: AsyncSession, payload: dict[str, object]) -> Principal:
    user_id = payload.get("uid")
    if not isinstance(user_id, int):
        raise Unauthorized("Некорректный токен")
    if payload.get("typ") != "user":
        raise Unauthorized("Некорректный тип токена")
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Пользователь не найден или отключён")
    session_id = payload.get("sid")
    if isinstance(session_id, str):
        active = await auth_service.active_session(session, session_id, user.id)
        if active is None:
            raise Unauthorized("Сессия отозвана", details={"reason": "session_revoked"})
    return Principal(
        actor_type="user",
        actor_id=user.email,
        is_superadmin=user.is_superadmin,
        tenant_id=user.tenant_id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        session_id=session_id if isinstance(session_id, str) else None,
        locale=user.locale,
    )


Ctx = Annotated[AppContext, Depends(get_ctx)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
PrincipalDep = Annotated[Principal, Depends(get_principal)]
