"""Collection-level access control for users, superadmins and the agent."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import Forbidden
from ..models import Collection, CollectionPermission
from ..security import Principal
from . import audit


def _permission(
    session: Session,
    principal: Principal,
    collection: Collection,
) -> CollectionPermission | None:
    if principal.user_id is None:
        return None
    return session.scalar(
        select(CollectionPermission).where(
            CollectionPermission.user_id == principal.user_id,
            CollectionPermission.collection_id == collection.id,
        ),
    )


def can_read(session: Session, principal: Principal, collection: Collection) -> bool:
    if principal.is_superadmin:
        return True
    permission = _permission(session, principal, collection)
    return permission is not None and (permission.can_read or permission.can_write)


def can_write(session: Session, principal: Principal, collection: Collection) -> bool:
    if principal.is_superadmin:
        return True
    permission = _permission(session, principal, collection)
    return permission is not None and permission.can_write


def permission_flags(
    session: Session,
    principal: Principal,
) -> dict[int, tuple[bool, bool]] | None:
    """``collection_id -> (can_read, can_write)``; ``None`` means «all collections»."""
    if principal.is_superadmin:
        return None
    if principal.user_id is None:
        return {}
    rows = session.scalars(
        select(CollectionPermission).where(CollectionPermission.user_id == principal.user_id),
    ).all()
    return {
        int(row.collection_id): (bool(row.can_read or row.can_write), bool(row.can_write))
        for row in rows
    }


def visible_collection_ids(session: Session, principal: Principal) -> set[int] | None:
    """``None`` means «all collections» (superadmin or agent)."""
    if principal.is_superadmin:
        return None
    if principal.user_id is None:
        return set()
    rows = session.scalars(
        select(CollectionPermission.collection_id).where(
            CollectionPermission.user_id == principal.user_id,
            CollectionPermission.can_read.is_(True) | CollectionPermission.can_write.is_(True),
        ),
    ).all()
    return {int(row) for row in rows}


def require_read(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    *,
    operation: str,
) -> None:
    if can_read(session, principal, collection):
        return
    audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Нет доступа к разделу",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        f"Нет доступа к разделу «{collection.name}»",
        details={"collection": collection.slug},
    )


def require_write(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    *,
    operation: str,
) -> None:
    if can_write(session, principal, collection):
        return
    audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Нет права на изменение раздела",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        f"Нет права на изменение раздела «{collection.name}»",
        details={"collection": collection.slug},
    )


def require_superadmin(
    ctx: AppContext,
    principal: Principal,
    *,
    operation: str,
    target: str | None = None,
) -> None:
    if principal.is_superadmin:
        return
    audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=target,
        reason="Требуются права супер-администратора",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden("Требуются права супер-администратора")
