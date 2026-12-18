from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import set_session_tenant
from crm_domain import events
from crm_domain.common import (
    TASK_PRIORITIES,
    TASK_STATUSES,
    iso,
    lower_column,
    paginate,
    parse_datetime,
    run_idempotent,
)
from crm_domain.contacts import service as contacts_service
from crm_domain.deals import service as deals_service
from crm_domain.task_queue import service as queue_service
from crm_domain.tasks.models import Reminder, Task

TASK_FIELDS = frozenset(
    {
        "title",
        "description",
        "contact_id",
        "company_id",
        "deal_id",
        "assignee",
        "due_at",
        "priority",
        "status",
        "remind_at",
        "reminder_at",
        "reminder_channel",
        "reminder_recipient",
    },
)
TASK_VIEWS = frozenset({"all", "mine", "overdue", "today"})
REMINDER_CHANNELS = frozenset({"in_app"})
REMINDER_STATUSES = frozenset({"pending", "sent", "cancelled"})
REMINDER_JOB_KIND = "crm.task.reminder"


def serialize_reminder(reminder: Reminder) -> dict[str, Any]:
    return {
        "id": reminder.id,
        "task_id": reminder.task_id,
        "remind_at": iso(reminder.remind_at),
        "channel": reminder.channel,
        "recipient": reminder.recipient,
        "status": reminder.status,
        "sent_at": iso(reminder.sent_at),
        "created_at": iso(reminder.created_at),
    }


def serialize_task(task: Task) -> dict[str, Any]:
    reminders = sorted(task.reminders, key=lambda item: item.id) if task.reminders is not None else []
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "contact_id": task.contact_id,
        "company_id": task.company_id,
        "deal_id": task.deal_id,
        "assignee": task.assignee,
        "due_at": iso(task.due_at),
        "priority": task.priority,
        "status": task.status,
        "completed_at": iso(task.completed_at),
        "created_by": task.created_by,
        "created_at": iso(task.created_at),
        "updated_at": iso(task.updated_at),
        "deleted_at": iso(task.deleted_at),
        "deleted_by": task.deleted_by,
        "reminders": [serialize_reminder(item) for item in reminders],
    }


def _text(value: Any, field: str, *, max_length: int, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValidationError(f"Поле «{field}» обязательно", details={"field": field})
        return None
    if not isinstance(value, str):
        raise ValidationError(f"Поле «{field}» должно быть строкой", details={"field": field})
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise ValidationError(f"Поле «{field}» обязательно", details={"field": field})
        return None
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Поле «{field}» длиннее {max_length} символов",
            details={"field": field, "max_length": max_length},
        )
    return cleaned


def _optional_id(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(f"Поле «{field}» должно быть целым числом", details={"field": field})
    return value


def _priority(value: Any) -> str:
    if value is None:
        return "normal"
    if not isinstance(value, str) or value not in TASK_PRIORITIES:
        raise ValidationError(
            "Недопустимый приоритет задачи",
            details={"field": "priority", "available": sorted(TASK_PRIORITIES)},
        )
    return value


def _status(value: Any) -> str:
    if not isinstance(value, str) or value not in TASK_STATUSES:
        raise ValidationError(
            "Недопустимый статус задачи",
            details={"field": "status", "available": sorted(TASK_STATUSES)},
        )
    return value


def _channel(value: Any) -> str:
    if value is None:
        return "in_app"
    if not isinstance(value, str) or value not in REMINDER_CHANNELS:
        raise ValidationError(
            "Недопустимый канал напоминания",
            details={"field": "channel", "available": sorted(REMINDER_CHANNELS)},
        )
    return value


def _reminder_time(payload: dict[str, Any]) -> tuple[bool, datetime | None]:
    present = "remind_at" in payload or "reminder_at" in payload
    if not present:
        return False, None
    raw = payload.get("remind_at", payload.get("reminder_at"))
    if raw is None:
        return True, None
    parsed = parse_datetime(raw, "remind_at")
    if parsed is None:
        return True, None
    return True, parsed


async def get_task(session: AsyncSession, task_id: int, *, include_deleted: bool = False) -> Task:
    task = await session.get(Task, task_id)
    if task is None or (task.deleted_at is not None and not include_deleted):
        raise NotFound(f"Задача {task_id} не найдена", details={"task_id": task_id})
    return task


async def get_reminder(session: AsyncSession, reminder_id: int) -> Reminder:
    reminder = await session.get(Reminder, reminder_id)
    if reminder is None:
        raise NotFound(f"Напоминание {reminder_id} не найдено", details={"reminder_id": reminder_id})
    return reminder


async def _validate_links(
    session: AsyncSession,
    *,
    contact_id: int | None,
    company_id: int | None,
    deal_id: int | None,
) -> None:
    await contacts_service.ensure_contact_exists(session, contact_id)
    await contacts_service.ensure_company_exists(session, company_id)
    await deals_service.ensure_deal_exists(session, deal_id)


async def _emit_task_events(
    task: Task,
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    name: str,
    title: str,
    extra: dict[str, Any] | None = None,
) -> None:
    targets: list[tuple[str, int]] = [("task", task.id)]
    if task.contact_id is not None:
        targets.append(("contact", task.contact_id))
    if task.company_id is not None:
        targets.append(("company", task.company_id))
    if task.deal_id is not None:
        targets.append(("deal", task.deal_id))
    for entity_type, entity_id in targets:
        data = {"task_id": task.id}
        if extra:
            data.update(extra)
        await events.emit(
            session,
            ctx,
            principal,
            name,
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "kind": "task",
                "title": title,
                "data": data,
            },
        )


async def _schedule_reminder(
    session: AsyncSession,
    ctx: AppContext,
    task: Task,
    *,
    remind_at: datetime,
    channel: str,
    recipient: str | None,
    tenant_id: int,
) -> Reminder:
    reminder = Reminder(
        tenant_id=tenant_id,
        task_id=task.id,
        remind_at=remind_at,
        channel=channel,
        recipient=recipient or task.assignee,
        status="pending",
    )
    session.add(reminder)
    await session.flush()
    await queue_service.enqueue(
        session,
        kind=REMINDER_JOB_KIND,
        payload={"reminder_id": reminder.id},
        run_at=remind_at,
        max_attempts=ctx.settings.task_queue_max_attempts,
        tenant_id=tenant_id,
    )
    return reminder


async def _cancel_pending_reminders(session: AsyncSession, task: Task) -> None:
    for reminder in task.reminders:
        if reminder.status == "pending":
            reminder.status = "cancelled"
    await session.flush()


async def list_tasks(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    view: str | None = None,
    assignee: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    contact_id: int | None = None,
    company_id: int | None = None,
    deal_id: int | None = None,
    q: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx
    resolved_view = view or "all"
    if resolved_view not in TASK_VIEWS:
        raise ValidationError(
            "Неизвестная выборка задач",
            details={"view": resolved_view, "available": sorted(TASK_VIEWS)},
        )
    statement = select(Task)
    if trash:
        statement = statement.where(Task.deleted_at.is_not(None))
    else:
        statement = statement.where(Task.deleted_at.is_(None))
    now = utcnow()
    if resolved_view == "mine":
        candidates = {
            item
            for item in (
                principal.email,
                principal.actor_id,
                principal.display_name,
                str(principal.user_id) if principal.user_id is not None else None,
            )
            if item
        }
        statement = statement.where(Task.assignee.in_(sorted(candidates)))
    elif resolved_view == "overdue":
        statement = statement.where(
            Task.due_at.is_not(None),
            Task.due_at < now,
            Task.status == "open",
        )
    elif resolved_view == "today":
        start = datetime(now.year, now.month, now.day)
        end = start + timedelta(days=1)
        statement = statement.where(
            Task.due_at.is_not(None),
            Task.due_at >= start,
            Task.due_at < end,
        )
    if assignee:
        statement = statement.where(Task.assignee == assignee)
    if status:
        statement = statement.where(Task.status == _status(status))
    if priority:
        statement = statement.where(Task.priority == _priority(priority))
    if contact_id is not None:
        statement = statement.where(Task.contact_id == contact_id)
    if company_id is not None:
        statement = statement.where(Task.company_id == company_id)
    if deal_id is not None:
        statement = statement.where(Task.deal_id == deal_id)
    if q:
        pattern = f"%{contacts_service._escape(q).lower()}%"
        statement = statement.where(
            or_(
                lower_column(session, Task.title).like(pattern, escape="\\"),
                lower_column(session, Task.description).like(pattern, escape="\\"),
            ),
        )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Task.id,
        secret="crm-tasks",
        scope="crm.tasks.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_task(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
        "view": resolved_view,
    }


async def create_task(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        unknown = sorted(set(payload) - TASK_FIELDS)
        if unknown:
            raise ValidationError("Неизвестные поля задачи", details={"fields": unknown})
        task = Task(
            tenant_id=principal.tenant_id,
            title=_text(payload.get("title"), "title", max_length=300, required=True) or "",
            description=_text(payload.get("description"), "description", max_length=5000),
            contact_id=_optional_id(payload.get("contact_id"), "contact_id"),
            company_id=_optional_id(payload.get("company_id"), "company_id"),
            deal_id=_optional_id(payload.get("deal_id"), "deal_id"),
            assignee=_text(payload.get("assignee"), "assignee", max_length=200),
            due_at=parse_datetime(payload.get("due_at"), "due_at"),
            priority=_priority(payload.get("priority")),
            status=_status(payload.get("status", "open")),
            created_by=principal.actor_id,
        )
        await _validate_links(
            session,
            contact_id=task.contact_id,
            company_id=task.company_id,
            deal_id=task.deal_id,
        )
        if task.status == "done":
            task.completed_at = utcnow()
        session.add(task)
        await session.flush()
        has_reminder, remind_at = _reminder_time(payload)
        if has_reminder and remind_at is not None:
            channel = _channel(payload.get("reminder_channel"))
            raw_recipient = payload.get("reminder_recipient")
            recipient = _text(raw_recipient, "reminder_recipient", max_length=320)
            await _schedule_reminder(
                session,
                ctx,
                task,
                remind_at=remind_at,
                channel=channel,
                recipient=recipient,
                tenant_id=principal.tenant_id,
            )
        await session.refresh(task, attribute_names=["reminders"])
        response = serialize_task(task)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.task.create",
            target=f"crm_task:{task.id}",
            details={"task": response},
        )
        await _emit_task_events(
            task,
            session,
            ctx,
            principal,
            "task.created",
            "Задача создана",
            {"title": task.title},
        )
        return response, str(task.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.tasks.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_task",
        operation="crm.task.create",
        target="crm_task:new",
        action=action,
    )


async def update_task(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    task_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        task = await get_task(session, task_id)
        unknown = sorted(set(payload) - TASK_FIELDS)
        if unknown:
            raise ValidationError("Неизвестные поля задачи", details={"fields": unknown})
        before = serialize_task(task)
        old_status = task.status
        if "title" in payload:
            task.title = _text(payload.get("title"), "title", max_length=300, required=True) or ""
        if "description" in payload:
            task.description = _text(payload.get("description"), "description", max_length=5000)
        if "contact_id" in payload:
            task.contact_id = _optional_id(payload.get("contact_id"), "contact_id")
        if "company_id" in payload:
            task.company_id = _optional_id(payload.get("company_id"), "company_id")
        if "deal_id" in payload:
            task.deal_id = _optional_id(payload.get("deal_id"), "deal_id")
        if "assignee" in payload:
            task.assignee = _text(payload.get("assignee"), "assignee", max_length=200)
        if "due_at" in payload:
            task.due_at = parse_datetime(payload.get("due_at"), "due_at")
        if "priority" in payload:
            task.priority = _priority(payload.get("priority"))
        if "status" in payload:
            task.status = _status(payload.get("status"))
        await _validate_links(
            session,
            contact_id=task.contact_id,
            company_id=task.company_id,
            deal_id=task.deal_id,
        )
        if task.status == "done" and old_status != "done":
            task.completed_at = utcnow()
            await _cancel_pending_reminders(session, task)
        elif task.status != "done" and old_status == "done":
            task.completed_at = None
        has_reminder, remind_at = _reminder_time(payload)
        if has_reminder:
            await _cancel_pending_reminders(session, task)
            if remind_at is not None:
                await _schedule_reminder(
                    session,
                    ctx,
                    task,
                    remind_at=remind_at,
                    channel=_channel(payload.get("reminder_channel")),
                    recipient=_text(
                        payload.get("reminder_recipient"),
                        "reminder_recipient",
                        max_length=320,
                    ),
                    tenant_id=principal.tenant_id,
                )
        task.updated_at = utcnow()
        await session.flush()
        await session.refresh(task, attribute_names=["reminders"])
        response = serialize_task(task)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.task.update",
            target=f"crm_task:{task.id}",
            details=audit.record_diff(before, response),
        )
        event_name = "task.completed" if task.status == "done" and old_status != "done" else "task.updated"
        event_title = "Задача выполнена" if event_name == "task.completed" else "Задача изменена"
        await _emit_task_events(task, session, ctx, principal, event_name, event_title)
        return response, str(task.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.tasks.update",
        idempotency_key=idempotency_key,
        payload={"task_id": task_id, "data": payload},
        resource_type="crm_task",
        operation="crm.task.update",
        target=f"crm_task:{task_id}",
        action=action,
    )


async def delete_task(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    task_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        task = await get_task(session, task_id)
        await _cancel_pending_reminders(session, task)
        task.deleted_at = utcnow()
        task.deleted_by = principal.actor_id
        task.updated_at = utcnow()
        await session.flush()
        response = {"deleted": True, "id": task_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.task.delete",
            target=f"crm_task:{task_id}",
        )
        await _emit_task_events(task, session, ctx, principal, "task.deleted", "Задача удалена")
        return response, str(task_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.tasks.delete",
        idempotency_key=idempotency_key,
        payload={"task_id": task_id},
        resource_type="crm_task",
        operation="crm.task.delete",
        target=f"crm_task:{task_id}",
        action=action,
    )


async def restore_task(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    task_id: int,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        task = await get_task(session, task_id, include_deleted=True)
        if task.deleted_at is None:
            return serialize_task(task), str(task.id)
        task.deleted_at = None
        task.deleted_by = None
        task.updated_at = utcnow()
        await session.flush()
        response = serialize_task(task)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.task.restore",
            target=f"crm_task:{task_id}",
        )
        await _emit_task_events(task, session, ctx, principal, "task.restored", "Задача восстановлена")
        return response, str(task.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.tasks.restore",
        idempotency_key=None,
        payload={"task_id": task_id},
        resource_type="crm_task",
        operation="crm.task.restore",
        target=f"crm_task:{task_id}",
        action=action,
    )


async def list_reminders(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    task_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    statement = select(Reminder)
    if task_id is not None:
        statement = statement.where(Reminder.task_id == task_id)
    if status:
        if status not in REMINDER_STATUSES:
            raise ValidationError(
                "Неизвестный статус напоминания",
                details={"status": status, "available": sorted(REMINDER_STATUSES)},
            )
        statement = statement.where(Reminder.status == status)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Reminder.id,
        secret="crm-reminders",
        scope="crm.reminders.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_reminder(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def create_reminder(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        unknown = sorted(set(payload) - {"task_id", "remind_at", "channel", "recipient"})
        if unknown:
            raise ValidationError("Неизвестные поля напоминания", details={"fields": unknown})
        task_id = _optional_id(payload.get("task_id"), "task_id")
        if task_id is None:
            raise ValidationError("Укажите задачу task_id", details={"field": "task_id"})
        task = await get_task(session, task_id)
        remind_at = parse_datetime(payload.get("remind_at"), "remind_at")
        if remind_at is None:
            raise ValidationError("Укажите время напоминания remind_at", details={"field": "remind_at"})
        channel = _channel(payload.get("channel"))
        recipient = _text(payload.get("recipient"), "recipient", max_length=320)
        reminder = await _schedule_reminder(
            session,
            ctx,
            task,
            remind_at=remind_at,
            channel=channel,
            recipient=recipient,
            tenant_id=principal.tenant_id,
        )
        response = serialize_reminder(reminder)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.reminder.create",
            target=f"crm_reminder:{reminder.id}",
            details={"task_id": task.id, "remind_at": iso(remind_at)},
        )
        await _emit_task_events(task, session, ctx, principal, "task.reminder_set", "Напоминание создано")
        return response, str(reminder.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.reminders.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_reminder",
        operation="crm.reminder.create",
        target="crm_reminder:new",
        action=action,
    )


async def delete_reminder(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    reminder_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        reminder = await get_reminder(session, reminder_id)
        if reminder.status == "pending":
            reminder.status = "cancelled"
            await session.flush()
        response = {"deleted": True, "id": reminder_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.reminder.delete",
            target=f"crm_reminder:{reminder_id}",
            details={"task_id": reminder.task_id},
        )
        return response, str(reminder_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.reminders.delete",
        idempotency_key=idempotency_key,
        payload={"reminder_id": reminder_id},
        resource_type="crm_reminder",
        operation="crm.reminder.delete",
        target=f"crm_reminder:{reminder_id}",
        action=action,
    )


async def handle_task_reminder(ctx: AppContext, payload: dict[str, Any]) -> None:
    raw_reminder_id = payload.get("reminder_id")
    if not isinstance(raw_reminder_id, int) or isinstance(raw_reminder_id, bool):
        raise ValidationError("В payload напоминания нет reminder_id", details={"payload": payload})
    async with ctx.session_factory() as session:
        reminder = await session.get(Reminder, raw_reminder_id)
        if reminder is None or reminder.status != "pending":
            return
        set_session_tenant(session, reminder.tenant_id)
        task = await session.get(Task, reminder.task_id)
        if task is None or task.deleted_at is not None:
            reminder.status = "cancelled"
            await session.commit()
            return
        now = utcnow()
        reminder_time = iso(reminder.remind_at)
        await events.emit(
            session,
            ctx,
            None,
            "notification.created",
            {
                "recipient": reminder.recipient or task.assignee,
                "kind": "task_reminder",
                "title": f"Напоминание: {task.title}",
                "body": task.description,
                "entity_type": "task",
                "entity_id": task.id,
            },
        )
        await events.emit(
            session,
            ctx,
            None,
            "task.reminder",
            {
                "entity_type": "task",
                "entity_id": task.id,
                "kind": "task",
                "title": f"Напоминание: {task.title}",
                "data": {"task_id": task.id, "reminder_id": reminder.id, "remind_at": reminder_time},
            },
        )
        reminder.status = "sent"
        reminder.sent_at = now
        await session.commit()
