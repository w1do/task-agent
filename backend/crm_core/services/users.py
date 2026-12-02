"""User management and per-collection permissions (superadmin/agent only)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import NameConflict, NotFound, ValidationError
from ..models import Collection, CollectionPermission, User
from ..security import hash_password

MIN_PASSWORD_LENGTH = 8


def _normalize_email(email: str) -> str:
    normalized = (email or "").strip().lower()
    if not normalized or "@" not in normalized:
        raise ValidationError("Некорректный email", details={"email": email})
    return normalized


def get_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise NotFound(f"Пользователь {user_id} не найден", details={"user_id": user_id})
    return user


def create_user(
    session: Session,
    *,
    email: str,
    password: str,
    display_name: str | None = None,
    is_superadmin: bool = False,
) -> User:
    normalized = _normalize_email(email)
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Пароль должен содержать не менее {MIN_PASSWORD_LENGTH} символов",
            details={"min_length": MIN_PASSWORD_LENGTH},
        )
    if session.scalar(select(User).where(User.email == normalized)) is not None:
        raise NameConflict(
            f"Пользователь с email {normalized} уже существует",
            details={"email": normalized},
        )
    user = User(
        email=normalized,
        password_hash=hash_password(password),
        display_name=display_name,
        is_superadmin=is_superadmin,
    )
    session.add(user)
    session.flush()
    return user


def serialize_user(session: Session, user: User) -> dict[str, Any]:
    permissions = []
    for permission in user.permissions:
        collection = session.get(Collection, permission.collection_id)
        permissions.append(
            {
                "slug": collection.slug if collection else None,
                "collection_id": permission.collection_id,
                "can_read": permission.can_read,
                "can_write": permission.can_write,
            },
        )
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "is_superadmin": user.is_superadmin,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "permissions": sorted(permissions, key=lambda item: item["slug"] or ""),
    }


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.email)).all())


def set_permission(
    session: Session,
    *,
    user: User,
    collection: Collection,
    can_read: bool,
    can_write: bool,
) -> CollectionPermission:
    if can_write and not can_read:
        can_read = True
    permission = session.scalar(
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
        )
        session.add(permission)
    else:
        permission.can_read = can_read
        permission.can_write = can_write
    session.flush()
    return permission


def revoke_permission(session: Session, *, user: User, collection: Collection) -> None:
    permission = session.scalar(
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
    session.delete(permission)
    session.flush()
