from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError
from crm_core.models import User, utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import session_tenant
from crm_domain import events
from crm_domain.common import (
    ACTIVITY_KINDS,
    ENTITY_TYPES,
    clean_mapping,
    iso,
    module_enabled,
    paginate,
    parse_datetime,
    run_idempotent,
)
from crm_domain.timeline.models import Activity, Comment, Mention, Notification

MANUAL_ACTIVITY_KINDS = frozenset({"call", "email", "meeting", "note"})
MENTION_PATTERN = re.compile(r"@([A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.-]+)?)")


def serialize_activity(activity: Activity) -> dict[str, Any]:
    return {
        "id": activity.id,
        "type": "activity",
        "entity_type": activity.entity_type,
        "entity_id": activity.entity_id,
        "kind": activity.kind,
        "title": activity.title,
        "body": activity.body,
        "data": dict(activity.data or {}),
        "actor_type": activity.actor_type,
        "actor_id": activity.actor_id,
        "occurred_at": iso(activity.occurred_at),
        "created_at": iso(activity.created_at),
    }


def serialize_comment(comment: Comment, mentions: list[Mention]) -> dict[str, Any]:
    return {
        "id": comment.id,
        "type": "comment",
        "entity_type": comment.entity_type,
        "entity_id": comment.entity_id,
        "author": comment.author,
        "body": comment.body,
        "mentions": [
            {"id": item.id, "identifier": item.identifier, "user_id": item.user_id}
            for item in mentions
        ],
        "created_at": iso(comment.created_at),
        "updated_at": iso(comment.updated_at),
    }


def serialize_notification(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "recipient": notification.recipient,
        "user_id": notification.user_id,
        "kind": notification.kind,
        "title": notification.title,
        "body": notification.body,
        "entity_type": notification.entity_type,
        "entity_id": notification.entity_id,
        "read_at": iso(notification.read_at),
        "created_at": iso(notification.created_at),
    }


def _validate_entity(entity_type: str, entity_id: int) -> None:
    if entity_type not in ENTITY_TYPES:
        raise ValidationError(
            "Неизвестный тип сущности",
            details={"entity_type": entity_type, "available": sorted(ENTITY_TYPES)},
        )
    if not isinstance(entity_id, int) or isinstance(entity_id, bool):
        raise ValidationError(
            "Идентификатор сущности должен быть целым числом",
            details={"field": "entity_id"},
        )


async def _resolve_user(session: AsyncSession, identifier: str) -> User | None:
    cleaned = identifier.strip().lower()
    if not cleaned:
        return None
    user = await session.scalar(
        select(User).where(func.lower(User.email) == cleaned).limit(1),
    )
    if user is not None:
        return user
    users = list((await session.scalars(select(User))).all())
    for item in users:
        email = item.email.lower()
        local = email.split("@", 1)[0]
        if local == cleaned:
            return item
        if item.display_name and item.display_name.strip().lower() == cleaned:
            return item
    return None


async def create_notification(
    session: AsyncSession,
    ctx: AppContext,
    *,
    recipient: str | None,
    kind: str,
    title: str,
    body: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    user_id: int | None = None,
) -> Notification | None:
    if not module_enabled(ctx, "crm_timeline"):
        return None
    resolved_recipient = recipient
    if user_id is None and resolved_recipient:
        user = await _resolve_user(session, resolved_recipient)
        if user is not None:
            user_id = user.id
            resolved_recipient = user.email
    if user_id is not None:
        user = await session.get(User, user_id)
        if user is not None:
            resolved_recipient = user.email
    if not resolved_recipient:
        resolved_recipient = "system"
    notification = Notification(
        recipient=resolved_recipient,
        user_id=user_id,
        kind=kind,
        title=title,
        body=body,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    tenant_id = session_tenant(session)
    if tenant_id is not None:
        notification.tenant_id = tenant_id
    session.add(notification)
    await session.flush()
    return notification


async def _timeline_event_hook(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal | None,
    name: str,
    payload: dict[str, Any],
) -> None:
    if not module_enabled(ctx, "crm_timeline"):
        return
    if name == "notification.created":
        raw_recipient = payload.get("recipient")
        recipient = raw_recipient if isinstance(raw_recipient, str) else None
        raw_user_id = payload.get("user_id")
        user_id = raw_user_id if isinstance(raw_user_id, int) and not isinstance(raw_user_id, bool) else None
        raw_entity_type = payload.get("entity_type")
        entity_type = raw_entity_type if isinstance(raw_entity_type, str) else None
        raw_entity_id = payload.get("entity_id")
        entity_id = (
            raw_entity_id
            if isinstance(raw_entity_id, int) and not isinstance(raw_entity_id, bool)
            else None
        )
        title = str(payload.get("title") or "Уведомление")
        raw_body = payload.get("body")
        body = raw_body if isinstance(raw_body, str) else None
        kind = str(payload.get("kind") or "system")
        await create_notification(
            session,
            ctx,
            recipient=recipient,
            kind=kind,
            title=title,
            body=body,
            entity_type=entity_type,
            entity_id=entity_id,
            user_id=user_id,
        )
        return
    raw_entity_type = payload.get("entity_type")
    raw_entity_id = payload.get("entity_id")
    if not isinstance(raw_entity_type, str) or raw_entity_type not in ENTITY_TYPES:
        return
    if not isinstance(raw_entity_id, int) or isinstance(raw_entity_id, bool):
        return
    raw_kind = payload.get("kind")
    kind = raw_kind if isinstance(raw_kind, str) and raw_kind in ACTIVITY_KINDS else "system"
    raw_body = payload.get("body")
    body = raw_body if isinstance(raw_body, str) else None
    raw_title = payload.get("title")
    title = raw_title if isinstance(raw_title, str) else name
    data = clean_mapping(payload.get("data"), "data")
    data = {"event": name, **data}
    actor = principal.actor if principal is not None else audit.Actor(actor_type="system", actor_id=None)
    activity = Activity(
        entity_type=raw_entity_type,
        entity_id=raw_entity_id,
        kind=kind,
        title=title,
        body=body,
        data=data,
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
        occurred_at=utcnow(),
    )
    session.add(activity)
    await session.flush()


events.register_event_hook(_timeline_event_hook)


async def list_timeline(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    entity_id: int,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    _validate_entity(entity_type, entity_id)
    statement = select(Activity).where(
        Activity.entity_type == entity_type,
        Activity.entity_id == entity_id,
    )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Activity.id,
        secret="crm-timeline",
        scope=f"crm.timeline:{entity_type}:{entity_id}",
        cursor=cursor,
        limit=limit,
        descending=False,
    )
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "items": [serialize_activity(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def add_activity(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    entity_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        _validate_entity(entity_type, entity_id)
        unknown = sorted(
            set(payload) - {"kind", "title", "body", "data", "occurred_at"},
        )
        if unknown:
            raise ValidationError("Неизвестные поля активности", details={"fields": unknown})
        raw_kind = payload.get("kind")
        if not isinstance(raw_kind, str) or raw_kind not in MANUAL_ACTIVITY_KINDS:
            raise ValidationError(
                "Недопустимый вид активности",
                details={"field": "kind", "available": sorted(MANUAL_ACTIVITY_KINDS)},
            )
        raw_title = payload.get("title")
        if raw_title is not None and not isinstance(raw_title, str):
            raise ValidationError("Заголовок активности должен быть строкой", details={"field": "title"})
        raw_body = payload.get("body")
        if raw_body is not None and not isinstance(raw_body, str):
            raise ValidationError("Текст активности должен быть строкой", details={"field": "body"})
        occurred_at = parse_datetime(payload.get("occurred_at"), "occurred_at") or utcnow()
        activity = Activity(
            tenant_id=principal.tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            kind=raw_kind,
            title=raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else raw_kind,
            body=raw_body,
            data=clean_mapping(payload.get("data"), "data"),
            actor_type=principal.actor_type,
            actor_id=principal.actor_id,
            occurred_at=occurred_at,
        )
        session.add(activity)
        await session.flush()
        response = serialize_activity(activity)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.activity.create",
            target=f"crm_activity:{activity.id}",
            details={"entity_type": entity_type, "entity_id": entity_id, "kind": raw_kind},
        )
        return response, str(activity.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.timeline.activity",
        idempotency_key=idempotency_key,
        payload={"entity_type": entity_type, "entity_id": entity_id, "data": payload},
        resource_type="crm_activity",
        operation="crm.activity.create",
        target=f"crm_{entity_type}:{entity_id}:activity",
        action=action,
    )


async def _mentions_by_comment(
    session: AsyncSession,
    comment_ids: list[int],
) -> dict[int, list[Mention]]:
    if not comment_ids:
        return {}
    rows = list(
        (await session.scalars(
            select(Mention).where(Mention.comment_id.in_(comment_ids)).order_by(Mention.id),
        )).all(),
    )
    grouped: dict[int, list[Mention]] = {}
    for row in rows:
        grouped.setdefault(row.comment_id, []).append(row)
    return grouped


async def list_comments(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    entity_id: int,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    _validate_entity(entity_type, entity_id)
    statement = select(Comment).where(
        Comment.entity_type == entity_type,
        Comment.entity_id == entity_id,
    )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Comment.id,
        secret="crm-comments",
        scope=f"crm.comments:{entity_type}:{entity_id}",
        cursor=cursor,
        limit=limit,
    )
    grouped = await _mentions_by_comment(session, [row.id for row in rows])
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "items": [serialize_comment(row, grouped.get(row.id, [])) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def add_comment(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    entity_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        _validate_entity(entity_type, entity_id)
        raw_body = payload.get("body")
        if not isinstance(raw_body, str) or not raw_body.strip():
            raise ValidationError("Текст комментария обязателен", details={"field": "body"})
        raw_author = payload.get("author")
        author = (
            raw_author.strip()
            if isinstance(raw_author, str) and raw_author.strip()
            else (principal.display_name or principal.email or principal.actor_id)
        )
        comment = Comment(
            tenant_id=principal.tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            author=author,
            body=raw_body.strip(),
        )
        session.add(comment)
        await session.flush()
        identifiers: list[str] = []
        for match in MENTION_PATTERN.finditer(raw_body):
            candidate = match.group(1).rstrip(".")
            if candidate and candidate.lower() not in {item.lower() for item in identifiers}:
                identifiers.append(candidate)
        mentions: list[Mention] = []
        for identifier in identifiers:
            user = await _resolve_user(session, identifier)
            mention = Mention(
                tenant_id=principal.tenant_id,
                comment_id=comment.id,
                identifier=identifier,
                user_id=user.id if user is not None else None,
            )
            session.add(mention)
            mentions.append(mention)
        await session.flush()
        for identifier in identifiers:
            found = next(
                (item for item in mentions if item.identifier.lower() == identifier.lower()),
                None,
            )
            await create_notification(
                session,
                ctx,
                recipient=identifier,
                kind="mention",
                title="Упоминание в комментарии",
                body=comment.body,
                entity_type=entity_type,
                entity_id=entity_id,
                user_id=found.user_id if found is not None else None,
            )
        response = serialize_comment(comment, mentions)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.comment.create",
            target=f"crm_comment:{comment.id}",
            details={
                "entity_type": entity_type,
                "entity_id": entity_id,
                "mentions": identifiers,
            },
        )
        await events.emit(
            session,
            ctx,
            principal,
            "comment.created",
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "kind": "comment",
                "title": "Комментарий",
                "body": comment.body,
                "data": {"comment_id": comment.id, "mentions": identifiers, "author": author},
            },
        )
        return response, str(comment.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.timeline.comment",
        idempotency_key=idempotency_key,
        payload={"entity_type": entity_type, "entity_id": entity_id, "data": payload},
        resource_type="crm_comment",
        operation="crm.comment.create",
        target=f"crm_{entity_type}:{entity_id}:comment",
        action=action,
    )


def _recipient_match(statement: Any, recipient: str) -> Any:
    lowered = recipient.lower()
    return statement.where(
        or_(
            func.lower(Notification.recipient) == lowered,
            Notification.recipient == recipient,
        ),
    )


async def list_notifications(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    recipient: str | None = None,
    unread_only: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx
    target = recipient or principal.email or principal.actor_id
    statement = select(Notification)
    if recipient != "*":
        statement = _recipient_match(statement, target)
    if unread_only:
        statement = statement.where(Notification.read_at.is_(None))
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Notification.id,
        secret="crm-notifications",
        scope="crm.notifications.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_notification(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def mark_notification_read(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    notification_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        notification = await session.get(Notification, notification_id)
        if notification is None:
            raise NotFound(
                f"Уведомление {notification_id} не найдено",
                details={"notification_id": notification_id},
            )
        if notification.read_at is None:
            notification.read_at = utcnow()
            await session.flush()
        response = serialize_notification(notification)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.notification.read",
            target=f"crm_notification:{notification.id}",
            details={"recipient": notification.recipient},
        )
        return response, str(notification.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.notifications.read",
        idempotency_key=idempotency_key,
        payload={"notification_id": notification_id},
        resource_type="crm_notification",
        operation="crm.notification.read",
        target=f"crm_notification:{notification_id}",
        action=action,
    )
