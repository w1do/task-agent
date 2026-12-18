from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..config import Settings
from ..errors import NameConflict, NotFound, ValidationError
from ..models import Collection, CollectionPermission, Role, User, UserRole
from ..security import hash_password
from .auth import validate_password_policy


def _normalize_email(email: str) -> str:
    normalized = (email or "").strip().lower()
    if not normalized or "@" not in normalized:
        raise ValidationError("Некорректный email", details={"email": email})
    return normalized


async def get_user(session: AsyncSession, user_id: int) -> User:
    user = await session.get(
        User,
        user_id,
        options=[selectinload(User.permissions), selectinload(User.roles)],
    )
    if user is None:
        raise NotFound(f"Пользователь {user_id} не найден", details={"user_id": user_id})
    return user


async def create_user(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    display_name: str | None = None,
    is_superadmin: bool = False,
    locale: str | None = None,
) -> User:
    normalized = _normalize_email(email)
    validate_password_policy(password, settings)
    if await session.scalar(select(User).where(User.email == normalized)) is not None:
        raise NameConflict(
            f"Пользователь с email {normalized} уже существует",
            details={"email": normalized},
        )
    resolved_locale: str | None = None
    if locale is not None:
        from ..i18n import normalize_locale

        resolved_locale = normalize_locale(settings, locale)
        if resolved_locale is None:
            raise ValidationError(
                "Недопустимая локаль пользователя",
                details={"locale": locale, "available": sorted(settings.locales)},
            )
    user = User(
        email=normalized,
        password_hash=hash_password(password),
        display_name=display_name,
        is_superadmin=is_superadmin,
        locale=resolved_locale,
    )
    session.add(user)
    await session.flush()
    return user


async def serialize_user(session: AsyncSession, user: User) -> dict[str, Any]:
    permissions = []
    for permission in user.permissions:
        collection = await session.get(Collection, permission.collection_id)
        permissions.append(
            {
                "slug": collection.slug if collection else None,
                "collection_id": permission.collection_id,
                "can_read": permission.can_read,
                "can_write": permission.can_write,
                "field_read_allow": permission.field_read_allow,
                "field_read_deny": permission.field_read_deny or [],
                "field_write_allow": permission.field_write_allow,
                "field_write_deny": permission.field_write_deny or [],
                "row_rules": permission.row_rules or [],
            },
        )
    roles = [
        {"id": role.id, "name": role.name}
        for role in sorted(user.roles, key=lambda item: item.name)
    ]
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "is_superadmin": user.is_superadmin,
        "is_active": user.is_active,
        "locale": user.locale,
        "locked_until": user.locked_until.isoformat() if user.locked_until else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "permissions": sorted(permissions, key=lambda item: item["slug"] or ""),
        "roles": roles,
    }


async def list_users(session: AsyncSession) -> list[User]:
    return list(
        (await session.scalars(
            select(User)
            .order_by(User.email)
            .options(selectinload(User.permissions), selectinload(User.roles)),
        )).all(),
    )


async def set_permission(
    session: AsyncSession,
    *,
    user: User,
    collection: Collection,
    can_read: bool,
    can_write: bool,
    field_read_allow: list[str] | None = None,
    field_read_deny: list[str] | None = None,
    field_write_allow: list[str] | None = None,
    field_write_deny: list[str] | None = None,
    row_rules: list[dict[str, Any]] | None = None,
    update_field_rights: bool = False,
) -> CollectionPermission:
    if can_write and not can_read:
        can_read = True
    permission = await session.scalar(
        select(CollectionPermission).where(
            CollectionPermission.user_id == user.id,
            CollectionPermission.collection_id == collection.id,
        ),
    )
    if permission is None:
        permission = CollectionPermission(
            user_id=user.id,
            collection_id=collection.id,
            can_read=can_read,
            can_write=can_write,
            field_read_allow=field_read_allow,
            field_read_deny=field_read_deny or [],
            field_write_allow=field_write_allow,
            field_write_deny=field_write_deny or [],
            row_rules=row_rules or [],
        )
        session.add(permission)
    else:
        permission.can_read = can_read
        permission.can_write = can_write
        if update_field_rights:
            permission.field_read_allow = field_read_allow
            permission.field_read_deny = field_read_deny or []
            permission.field_write_allow = field_write_allow
            permission.field_write_deny = field_write_deny or []
            permission.row_rules = row_rules or []
    await session.flush()
    return permission


async def revoke_permission(session: AsyncSession, *, user: User, collection: Collection) -> None:
    permission = await session.scalar(
        select(CollectionPermission).where(
            CollectionPermission.user_id == user.id,
            CollectionPermission.collection_id == collection.id,
        ),
    )
    if permission is None:
        raise NotFound(
            f"Доступ к разделу «{collection.slug}» не выдан",
            details={"user_id": user.id, "collection": collection.slug},
        )
    await session.delete(permission)
    await session.flush()


async def set_user_roles(
    session: AsyncSession,
    user: User,
    role_ids: list[int],
) -> list[Role]:
    unique_ids = sorted(set(role_ids))
    roles = list(
        (await session.scalars(select(Role).where(Role.id.in_(unique_ids)))).all(),
    ) if unique_ids else []
    missing = sorted(set(unique_ids) - {role.id for role in roles})
    if missing:
        raise NotFound("Роль не найдена", details={"missing_role_ids": missing})
    await session.execute(delete(UserRole).where(UserRole.user_id == user.id))
    for role in roles:
        session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.flush()
    session.expire(user, ["roles"])
    return roles


async def list_user_roles(session: AsyncSession, user_id: int) -> list[Role]:
    return list(
        (await session.scalars(
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
            .order_by(Role.id),
        )).all(),
    )
