from __future__ import annotations

import hmac
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..config import Settings
from ..errors import TooManyAttempts, Unauthorized, ValidationError
from ..models import AuthSession, PasswordResetToken, RefreshToken, User, utcnow
from ..security import (
    create_access_token,
    generate_refresh_token,
    generate_reset_token,
    hash_password,
    hash_secret,
    verify_password,
)
from ..tenancy import set_session_tenant
from . import tenants as tenants_service


def validate_password_policy(password: str, settings: Settings) -> None:
    minimum = settings.password_min_length
    if len(password or "") < minimum:
        raise ValidationError(
            f"Пароль должен содержать не менее {minimum} символов",
            details={"min_length": minimum},
        )


async def ensure_superadmin(session: AsyncSession, settings: Settings) -> tuple[User, bool]:
    tenant = await tenants_service.ensure_default_tenant(session)
    set_session_tenant(session, tenant.id)
    email = settings.superadmin_email.strip().lower()
    user = await session.scalar(
        select(User).where(User.email == email, User.tenant_id == tenant.id),
    )
    if user is not None:
        if not user.is_superadmin:
            user.is_superadmin = True
            await session.commit()
        return user, False
    user = User(
        email=email,
        password_hash=hash_password(settings.superadmin_password.get_secret_value()),
        display_name="Супер-администратор",
        is_superadmin=True,
        is_active=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user, True


async def authenticate(
    session: AsyncSession,
    settings: Settings,
    email: str,
    password: str,
) -> User:
    normalized = email.strip().lower()
    user = await session.scalar(
        select(User)
        .where(User.email == normalized)
        .options(selectinload(User.permissions), selectinload(User.roles)),
    )
    now = utcnow()
    if user is None:
        raise Unauthorized("Неверный email или пароль")
    if user.locked_until is not None and user.locked_until > now:
        raise TooManyAttempts(
            "Вход временно заблокирован после неудачных попыток",
            details={
                "locked_until": user.locked_until.isoformat(),
                "retry_after_seconds": int((user.locked_until - now).total_seconds()) + 1,
            },
        )
    if not user.is_active or not verify_password(password, user.password_hash):
        user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.login_max_attempts:
            user.locked_until = now + timedelta(seconds=settings.login_lockout_seconds)
            await session.commit()
            raise TooManyAttempts(
                "Превышено число неудачных попыток входа",
                details={
                    "attempts": user.failed_login_attempts,
                    "locked_until": user.locked_until.isoformat(),
                    "retry_after_seconds": settings.login_lockout_seconds,
                },
            )
        await session.commit()
        raise Unauthorized("Неверный email или пароль")
    user.failed_login_attempts = 0
    user.locked_until = None
    await session.commit()
    return user


async def create_session_tokens(
    session: AsyncSession,
    settings: Settings,
    user: User,
) -> tuple[str, int, str, int]:
    session_id = uuid4().hex
    auth_session = AuthSession(id=session_id, user_id=user.id)
    session.add(auth_session)
    refresh_raw, refresh_hash = generate_refresh_token()
    refresh_ttl = settings.refresh_token_ttl_seconds
    session.add(
        RefreshToken(
            session_id=session_id,
            token_hash=refresh_hash,
            expires_at=utcnow() + timedelta(seconds=refresh_ttl),
        ),
    )
    access_token, access_ttl = create_access_token(
        settings,
        user_id=user.id,
        email=user.email,
        session_id=session_id,
    )
    await session.flush()
    return access_token, access_ttl, refresh_raw, refresh_ttl


async def _revoke_sessions(
    session: AsyncSession,
    *,
    user_id: int | None = None,
    session_id: str | None = None,
    reason: str,
) -> None:
    now = utcnow()
    statement = select(AuthSession.id).where(AuthSession.revoked_at.is_(None))
    if user_id is not None:
        statement = statement.where(AuthSession.user_id == user_id)
    if session_id is not None:
        statement = statement.where(AuthSession.id == session_id)
    session_ids = list((await session.scalars(statement)).all())
    if not session_ids:
        return
    await session.execute(
        update(AuthSession)
        .where(AuthSession.id.in_(session_ids), AuthSession.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason=reason),
    )
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.session_id.in_(session_ids), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now),
    )


async def revoke_user_sessions(
    session: AsyncSession,
    user_id: int,
    reason: str,
) -> None:
    await _revoke_sessions(session, user_id=user_id, reason=reason)


async def refresh_tokens(
    session: AsyncSession,
    settings: Settings,
    raw_refresh: str,
) -> tuple[User, str, int, str, int]:
    candidate = hash_secret(raw_refresh)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == candidate))
    if row is None or not hmac.compare_digest(row.token_hash, candidate):
        raise Unauthorized("Недействительный refresh-токен")
    now = utcnow()
    auth_session = await session.get(AuthSession, row.session_id)
    if auth_session is None:
        raise Unauthorized("Сессия не найдена")
    if row.used_at is not None or row.revoked_at is not None:
        await _revoke_sessions(session, session_id=row.session_id, reason="refresh_reuse")
        await session.commit()
        raise Unauthorized(
            "Refresh-токен уже использован; сессия отозвана",
            details={"reuse_detected": True},
        )
    if auth_session.revoked_at is not None:
        raise Unauthorized("Сессия отозвана")
    if row.expires_at <= now:
        row.revoked_at = now
        await session.commit()
        raise Unauthorized("Refresh-токен истёк")
    user = await session.scalar(
        select(User)
        .where(User.id == auth_session.user_id)
        .options(selectinload(User.permissions), selectinload(User.roles)),
    )
    if user is None or not user.is_active:
        raise Unauthorized("Пользователь не найден или отключён")
    set_session_tenant(session, user.tenant_id)
    row.used_at = now
    refresh_raw, refresh_hash = generate_refresh_token()
    refresh_ttl = settings.refresh_token_ttl_seconds
    session.add(
        RefreshToken(
            session_id=auth_session.id,
            token_hash=refresh_hash,
            expires_at=now + timedelta(seconds=refresh_ttl),
        ),
    )
    access_token, access_ttl = create_access_token(
        settings,
        user_id=user.id,
        email=user.email,
        session_id=auth_session.id,
    )
    await session.commit()
    return user, access_token, access_ttl, refresh_raw, refresh_ttl


async def logout(
    session: AsyncSession,
    user_id: int,
    refresh_token: str | None = None,
) -> None:
    if refresh_token:
        candidate = hash_secret(refresh_token)
        row = await session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == candidate),
        )
        if row is not None:
            auth_session = await session.get(AuthSession, row.session_id)
            if auth_session is not None and auth_session.user_id == user_id:
                await _revoke_sessions(session, session_id=row.session_id, reason="logout")
        await session.commit()
        return
    await _revoke_sessions(session, user_id=user_id, reason="logout")
    await session.commit()


async def active_session(
    session: AsyncSession,
    session_id: str,
    user_id: int,
) -> AuthSession | None:
    row = await session.get(AuthSession, session_id)
    if row is None or row.user_id != user_id or row.revoked_at is not None:
        return None
    return row


async def change_password(
    session: AsyncSession,
    settings: Settings,
    user: User,
    *,
    current_password: str,
    new_password: str,
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise Unauthorized("Текущий пароль неверен")
    validate_password_policy(new_password, settings)
    user.password_hash = hash_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    await _revoke_sessions(session, user_id=user.id, reason="password_change")
    await session.commit()


async def create_password_reset_token(
    session: AsyncSession,
    settings: Settings,
    user: User,
) -> tuple[str, int]:
    raw_token, token_hash = generate_reset_token()
    ttl = settings.password_reset_ttl_seconds
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=utcnow() + timedelta(seconds=ttl),
        ),
    )
    await session.commit()
    return raw_token, ttl


async def reset_password_with_token(
    session: AsyncSession,
    settings: Settings,
    *,
    token: str,
    new_password: str,
) -> User:
    validate_password_policy(new_password, settings)
    candidate = hash_secret(token)
    row = await session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == candidate),
    )
    now = utcnow()
    if (
        row is None
        or not hmac.compare_digest(row.token_hash, candidate)
        or row.used_at is not None
        or row.expires_at <= now
    ):
        raise Unauthorized(
            "Недействительный или истёкший токен сброса пароля",
            details={"reason": "invalid_reset_token"},
        )
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Пользователь не найден или отключён")
    set_session_tenant(session, user.tenant_id)
    user.password_hash = hash_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    row.used_at = now
    await _revoke_sessions(session, user_id=user.id, reason="password_reset")
    await session.commit()
    return user
