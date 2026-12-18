from __future__ import annotations

import contextvars
import importlib
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import session_tenant, set_session_tenant
from crm_domain import events
from crm_domain.automations.models import Automation, AutomationRun
from crm_domain.common import (
    clean_mapping,
    clean_tags,
    iso,
    module_enabled,
    paginate,
    parse_datetime,
    run_idempotent,
)
from crm_domain.contacts.models import Company, Contact
from crm_domain.contacts.service import serialize_company, serialize_contact
from crm_domain.deals.models import Deal
from crm_domain.deals.service import serialize_deal
from crm_domain.task_queue import service as queue_service
from crm_domain.tasks.models import Task
from crm_domain.tasks.service import serialize_task
from crm_domain.timeline.models import Comment, Notification
from crm_domain.timeline.service import create_notification

AUTOMATION_JOB_KIND = "crm.automation.run"
ACTION_TYPES = frozenset(
    {"create_task", "send_webhook", "add_comment", "update_field", "notify_user"},
)
RUN_STATUSES = frozenset({"success", "skipped", "failed"})
CONDITION_OPERATORS = frozenset(
    {"eq", "ne", "in", "not_in", "contains", "gt", "gte", "lt", "lte", "exists", "empty"},
)
ENTITY_UPDATES: dict[str, tuple[Any, ...]] = {
    "contact": (
        "name",
        "first_name",
        "last_name",
        "email",
        "phone",
        "external_id",
        "position",
        "owner",
        "company_id",
        "tags",
        "custom_fields",
    ),
    "company": (
        "name",
        "domain",
        "email",
        "phone",
        "external_id",
        "owner",
        "description",
        "tags",
        "custom_fields",
    ),
    "deal": (
        "title",
        "description",
        "contact_id",
        "company_id",
        "amount_minor",
        "currency",
        "external_id",
        "owner",
        "tags",
        "custom_fields",
    ),
    "task": (
        "title",
        "description",
        "contact_id",
        "company_id",
        "deal_id",
        "assignee",
        "due_at",
        "priority",
        "status",
    ),
}
AUTOMATION_DEPTH: contextvars.ContextVar[int] = contextvars.ContextVar(
    "crm_automation_depth",
    default=0,
)


def _serialize_automation(automation: Automation) -> dict[str, Any]:
    return {
        "id": automation.id,
        "name": automation.name,
        "description": automation.description,
        "trigger_event": automation.trigger_event,
        "conditions": dict(automation.conditions or {}),
        "actions": list(automation.actions or []),
        "enabled": automation.enabled,
        "created_by": automation.created_by,
        "created_at": iso(automation.created_at),
        "updated_at": iso(automation.updated_at),
    }


def _serialize_run(run: AutomationRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "automation_id": run.automation_id,
        "event_id": run.event_id,
        "event_type": run.event_type,
        "status": run.status,
        "condition_matched": run.condition_matched,
        "result": dict(run.result or {}),
        "error": run.error,
        "created_at": iso(run.created_at),
    }


def _validate_actions(actions: Any) -> list[dict[str, Any]]:
    if not isinstance(actions, list) or not actions:
        raise ValidationError("Укажите действия автоматизации", details={"field": "actions"})
    cleaned: list[dict[str, Any]] = []
    for index, raw in enumerate(actions):
        if not isinstance(raw, dict):
            raise ValidationError(
                "Действие автоматизации должно быть объектом",
                details={"field": "actions", "index": index},
            )
        action_type = raw.get("type")
        if not isinstance(action_type, str) or action_type not in ACTION_TYPES:
            raise ValidationError(
                "Неизвестный тип действия автоматизации",
                details={"field": "actions", "index": index, "available": sorted(ACTION_TYPES)},
            )
        cleaned.append(dict(raw))
    return cleaned


def _validate_conditions(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("Условия автоматизации должны быть объектом", details={"field": "conditions"})
    if raw:
        _check_condition(raw)
    return dict(raw)


def _check_condition(node: dict[str, Any]) -> None:
    for group in ("all", "any"):
        if group in node:
            items = node[group]
            if not isinstance(items, list):
                raise ValidationError(
                    f"Условие {group} должно быть списком",
                    details={"field": "conditions", "group": group},
                )
            for item in items:
                if not isinstance(item, dict):
                    raise ValidationError(
                        "Условие должно быть объектом",
                        details={"field": "conditions", "group": group},
                    )
                _check_condition(item)
            return
    if "not" in node:
        inner = node["not"]
        if not isinstance(inner, dict):
            raise ValidationError("Условие not должно быть объектом", details={"field": "conditions"})
        _check_condition(inner)
        return
    if "field" not in node:
        raise ValidationError(
            "Условие должно содержать field или группу all/any/not",
            details={"field": "conditions"},
        )
    field = node.get("field")
    if not isinstance(field, str) or not field.strip():
        raise ValidationError("Поле условия должно быть строкой", details={"field": "conditions"})
    operator = node.get("op", "eq")
    if operator not in CONDITION_OPERATORS:
        raise ValidationError(
            "Неизвестный оператор условия",
            details={"field": "conditions", "op": operator, "available": sorted(CONDITION_OPERATORS)},
        )


def _resolve_path(context: dict[str, Any], path: str) -> Any:
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    if operator == "exists":
        return not _is_empty(actual)
    if operator == "empty":
        return _is_empty(actual)
    if operator == "in":
        return isinstance(expected, list) and actual in expected
    if operator == "not_in":
        return isinstance(expected, list) and actual not in expected
    if operator == "contains":
        if actual is None:
            return False
        if isinstance(actual, list):
            return any(item == expected for item in actual)
        return str(expected).lower() in str(actual).lower()
    if operator == "eq":
        if isinstance(actual, (int, float)) and not isinstance(actual, bool):
            try:
                return float(actual) == float(expected)
            except (TypeError, ValueError):
                return False
        return bool(actual == expected)
    if operator == "ne":
        return not _compare(actual, "eq", expected)
    left_number = _number(actual)
    right_number = _number(expected)
    if left_number is None or right_number is None:
        if operator == "gt":
            return actual is not None and expected is not None and str(actual) > str(expected)
        if operator == "gte":
            return actual is not None and expected is not None and str(actual) >= str(expected)
        if operator == "lt":
            return actual is not None and expected is not None and str(actual) < str(expected)
        return actual is not None and expected is not None and str(actual) <= str(expected)
    if operator == "gt":
        return left_number > right_number
    if operator == "gte":
        return left_number >= right_number
    if operator == "lt":
        return left_number < right_number
    return left_number <= right_number


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().replace(",", "."))
    except ValueError:
        return None


def evaluate_condition(condition: dict[str, Any], context: dict[str, Any]) -> bool:
    if not condition:
        return True
    if "all" in condition:
        return all(evaluate_condition(item, context) for item in condition["all"])
    if "any" in condition:
        return any(evaluate_condition(item, context) for item in condition["any"])
    if "not" in condition:
        return not evaluate_condition(condition["not"], context)
    field = str(condition["field"])
    operator = str(condition.get("op", "eq"))
    actual = _resolve_path(context, field)
    return _compare(actual, operator, condition.get("value"))


async def _entity_context(
    session: AsyncSession,
    entity_type: str | None,
    entity_id: int | None,
    event_payload: dict[str, Any],
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "event": event_payload,
        "data": event_payload.get("data") if isinstance(event_payload.get("data"), dict) else {},
    }
    if entity_type is None or entity_id is None:
        return context
    entity: Any = None
    if entity_type == "contact":
        entity = await session.get(Contact, entity_id)
        if entity is not None:
            context.update(serialize_contact(entity))
    elif entity_type == "company":
        entity = await session.get(Company, entity_id)
        if entity is not None:
            context.update(serialize_company(entity))
    elif entity_type == "deal":
        entity = await session.get(Deal, entity_id)
        if entity is not None:
            context.update(serialize_deal(entity))
    elif entity_type == "task":
        entity = await session.get(Task, entity_id)
        if entity is not None:
            context.update(serialize_task(entity))
    return context


def _target(
    action: dict[str, Any],
    event_payload: dict[str, Any],
) -> tuple[str | None, int | None]:
    raw_type = action.get("entity_type", event_payload.get("entity_type"))
    raw_id = action.get("entity_id", event_payload.get("entity_id"))
    entity_type = raw_type if isinstance(raw_type, str) else None
    entity_id = raw_id if isinstance(raw_id, int) and not isinstance(raw_id, bool) else None
    return entity_type, entity_id


async def _execute_action(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    automation: Automation,
    action: dict[str, Any],
    event_payload: dict[str, Any],
    event_id: int | None,
    tenant_id: int,
) -> dict[str, Any]:
    action_type = str(action["type"])
    if action_type == "create_task":
        raw_title = action.get("title")
        if not isinstance(raw_title, str) or not raw_title.strip():
            raise ValidationError("Действие create_task требует title", details={"field": "title"})
        entity_type, entity_id = _target(action, event_payload)
        contact_id = action.get("contact_id")
        company_id = action.get("company_id")
        deal_id = action.get("deal_id")
        if entity_type == "contact" and contact_id is None:
            contact_id = entity_id
        if entity_type == "company" and company_id is None:
            company_id = entity_id
        if entity_type == "deal" and deal_id is None:
            deal_id = entity_id
        due_at = parse_datetime(action.get("due_at"), "due_at")
        task = Task(
            tenant_id=tenant_id,
            title=raw_title.strip(),
            description=(
                action.get("description")
                if isinstance(action.get("description"), str)
                else None
            ),
            contact_id=(
                contact_id
                if isinstance(contact_id, int) and not isinstance(contact_id, bool)
                else None
            ),
            company_id=(
                company_id
                if isinstance(company_id, int) and not isinstance(company_id, bool)
                else None
            ),
            deal_id=(
                deal_id
                if isinstance(deal_id, int) and not isinstance(deal_id, bool)
                else None
            ),
            assignee=action.get("assignee") if isinstance(action.get("assignee"), str) else None,
            due_at=due_at,
            priority=action.get("priority") if isinstance(action.get("priority"), str) else "normal",
            status="open",
            created_by=f"automation:{automation.id}",
        )
        session.add(task)
        await session.flush()
        await events.emit(
            session,
            ctx,
            principal,
            "task.created",
            {
                "entity_type": "task",
                "entity_id": task.id,
                "kind": "task",
                "title": "Задача создана автоматизацией",
                "data": {"task_id": task.id, "automation_id": automation.id},
            },
        )
        return {"type": "create_task", "task_id": task.id}
    if action_type == "add_comment":
        body = action.get("body")
        if not isinstance(body, str) or not body.strip():
            raise ValidationError("Действие add_comment требует body", details={"field": "body"})
        entity_type, entity_id = _target(action, event_payload)
        if entity_type is None or entity_id is None:
            raise ValidationError(
                "Действие add_comment требует сущность",
                details={"field": "entity_type"},
            )
        comment = Comment(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            author=f"automation:{automation.id}",
            body=body.strip(),
        )
        session.add(comment)
        await session.flush()
        await events.emit(
            session,
            ctx,
            principal,
            "comment.created",
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "kind": "comment",
                "title": "Комментарий автоматизации",
                "body": body.strip(),
                "data": {"comment_id": comment.id, "automation_id": automation.id},
            },
        )
        return {"type": "add_comment", "comment_id": comment.id}
    if action_type == "update_field":
        field = action.get("field")
        if not isinstance(field, str) or not field:
            raise ValidationError("Действие update_field требует field", details={"field": "field"})
        entity_type, entity_id = _target(action, event_payload)
        if entity_type is None or entity_id is None or entity_type not in ENTITY_UPDATES:
            raise ValidationError(
                "Действие update_field требует сущность",
                details={"field": "entity_type"},
            )
        if field not in ENTITY_UPDATES[entity_type]:
            raise ValidationError(
                f"Поле «{field}» нельзя изменить автоматизацией",
                details={"field": field, "available": sorted(ENTITY_UPDATES[entity_type])},
            )
        model: Any
        if entity_type == "contact":
            model = Contact
        elif entity_type == "company":
            model = Company
        elif entity_type == "deal":
            model = Deal
        else:
            model = Task
        entity = await session.get(model, entity_id)
        if entity is None:
            raise NotFound(
                f"Сущность {entity_type} {entity_id} не найдена",
                details={"entity_type": entity_type, "entity_id": entity_id},
            )
        value = action.get("value")
        if field == "tags":
            value = clean_tags(value)
        elif field == "custom_fields":
            value = clean_mapping(value, "custom_fields")
        elif field == "due_at":
            value = parse_datetime(value, "due_at")
        elif field in {"company_id", "contact_id", "deal_id"}:
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValidationError(
                    f"Поле «{field}» должно быть целым числом",
                    details={"field": field},
                )
        setattr(entity, field, value)
        if hasattr(entity, "updated_at"):
            entity.updated_at = utcnow()
        await session.flush()
        await events.emit(
            session,
            ctx,
            principal,
            f"{entity_type}.updated",
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "title": "Изменено автоматизацией",
                "data": {"field": field, "automation_id": automation.id},
            },
        )
        return {"type": "update_field", "field": field}
    if action_type == "notify_user":
        recipient = action.get("recipient")
        title = action.get("title")
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValidationError("Действие notify_user требует recipient", details={"field": "recipient"})
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("Действие notify_user требует title", details={"field": "title"})
        entity_type, entity_id = _target(action, event_payload)
        notification = await create_notification(
            session,
            ctx,
            recipient=recipient.strip(),
            kind=str(action.get("kind") or "automation"),
            title=title.strip(),
            body=action.get("body") if isinstance(action.get("body"), str) else None,
            entity_type=entity_type,
            entity_id=entity_id,
        )
        return {
            "type": "notify_user",
            "notification_id": notification.id if notification is not None else None,
        }
    if action_type == "send_webhook":
        url = action.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValidationError("Действие send_webhook требует url", details={"field": "url"})
        if not module_enabled(ctx, "crm_webhooks"):
            raise ValidationError(
                "Модуль вебхуков выключен",
                details={"module": "crm_webhooks"},
            )
        webhooks = importlib.import_module("crm_domain.webhooks.service")
        validated = await webhooks.validate_webhook_url(ctx, url.strip())
        delivery_model = importlib.import_module("crm_domain.webhooks.models").WebhookDelivery
        job_kind = str(webhooks.DELIVERY_JOB_KIND)
        delivery = delivery_model(
            tenant_id=tenant_id,
            subscription_id=None,
            event_id=event_id,
            url=validated,
            status="pending",
        )
        session.add(delivery)
        await session.flush()
        await queue_service.enqueue(
            session,
            kind=job_kind,
            payload={"delivery_id": delivery.id, "tenant_id": tenant_id},
            max_attempts=ctx.settings.task_queue_max_attempts,
            tenant_id=tenant_id,
        )
        return {"type": "send_webhook", "delivery_id": delivery.id}
    raise ValidationError(
        "Неизвестный тип действия автоматизации",
        details={"type": action_type, "available": sorted(ACTION_TYPES)},
    )


async def run_automation_job(ctx: AppContext, job_payload: dict[str, Any]) -> None:
    raw_automation_id = job_payload.get("automation_id")
    if not isinstance(raw_automation_id, int) or isinstance(raw_automation_id, bool):
        raise ValidationError("В payload автоматизации нет automation_id", details={"payload": job_payload})
    raw_event = job_payload.get("event_payload")
    event_payload = raw_event if isinstance(raw_event, dict) else {}
    raw_event_id = job_payload.get("event_id")
    event_id = raw_event_id if isinstance(raw_event_id, int) and not isinstance(raw_event_id, bool) else None
    raw_depth = job_payload.get("depth")
    depth = raw_depth if isinstance(raw_depth, int) and not isinstance(raw_depth, bool) else 1
    event_type = str(job_payload.get("event_type") or "")
    token = AUTOMATION_DEPTH.set(depth)
    try:
        async with ctx.session_factory() as session:
            automation = await session.get(Automation, raw_automation_id)
            if automation is None or not automation.enabled:
                return
            tenant_id = automation.tenant_id
            set_session_tenant(session, tenant_id)
            if event_id is not None:
                existing = await session.scalar(
                    select(AutomationRun).where(
                        AutomationRun.automation_id == automation.id,
                        AutomationRun.event_id == event_id,
                        AutomationRun.status.in_(("success", "skipped")),
                    ).limit(1),
                )
                if existing is not None:
                    return
            principal = Principal(
                actor_type="system",
                actor_id=f"automation:{automation.id}",
                is_superadmin=True,
                tenant_id=tenant_id,
            )
            context = await _entity_context(
                session,
                event_payload.get("entity_type")
                if isinstance(event_payload.get("entity_type"), str)
                else None,
                event_payload.get("entity_id")
                if isinstance(event_payload.get("entity_id"), int)
                and not isinstance(event_payload.get("entity_id"), bool)
                else None,
                event_payload,
            )
            matched = evaluate_condition(dict(automation.conditions or {}), context)
            if not matched:
                run = AutomationRun(
                    tenant_id=tenant_id,
                    automation_id=automation.id,
                    event_id=event_id,
                    event_type=event_type or automation.trigger_event,
                    status="skipped",
                    condition_matched=False,
                    result={"condition": False},
                )
                session.add(run)
                await session.commit()
                return
            results: list[dict[str, Any]] = []
            for action in automation.actions or []:
                results.append(
                    await _execute_action(
                        session,
                        ctx,
                        principal,
                        automation,
                        dict(action),
                        event_payload,
                        event_id,
                        tenant_id,
                    ),
                )
            run = AutomationRun(
                tenant_id=tenant_id,
                automation_id=automation.id,
                event_id=event_id,
                event_type=event_type or automation.trigger_event,
                status="success",
                condition_matched=True,
                result={"actions": results},
            )
            session.add(run)
            await session.commit()
    except Exception as exc:
        async with ctx.session_factory() as session:
            automation = await session.get(Automation, raw_automation_id)
            if automation is not None:
                set_session_tenant(session, automation.tenant_id)
                session.add(
                    AutomationRun(
                        tenant_id=automation.tenant_id,
                        automation_id=automation.id,
                        event_id=event_id,
                        event_type=event_type or automation.trigger_event,
                        status="failed",
                        condition_matched=False,
                        result={},
                        error=str(exc) or type(exc).__name__,
                    ),
                )
                await session.commit()
        raise
    finally:
        AUTOMATION_DEPTH.reset(token)


async def _schedule_automations(
    session: AsyncSession,
    ctx: AppContext,
    _principal: Principal | None,
    name: str,
    payload: dict[str, Any],
    event_id: int | None,
) -> None:
    if not module_enabled(ctx, "crm_automations"):
        return
    if AUTOMATION_DEPTH.get() >= ctx.settings.automation_max_depth:
        return
    tenant_id = session_tenant(session)
    if tenant_id is None:
        return
    automations = list(
        (await session.scalars(
            select(Automation).where(
                Automation.tenant_id == tenant_id,
                Automation.trigger_event == name,
                Automation.enabled.is_(True),
            ),
        )).all(),
    )
    if not automations:
        return
    for automation in automations:
        await queue_service.enqueue(
            session,
            kind=AUTOMATION_JOB_KIND,
            payload={
                "automation_id": automation.id,
                "event_type": name,
                "event_payload": dict(payload),
                "event_id": event_id,
                "depth": AUTOMATION_DEPTH.get() + 1,
            },
            max_attempts=ctx.settings.task_queue_max_attempts,
            tenant_id=tenant_id,
        )


events.register_event_subscriber(_schedule_automations)


async def get_automation(session: AsyncSession, automation_id: int) -> Automation:
    automation = await session.get(Automation, automation_id)
    if automation is None:
        raise NotFound(f"Автоматизация {automation_id} не найдена", details={"automation_id": automation_id})
    return automation


async def create_automation(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        allowed = {"name", "description", "trigger_event", "conditions", "actions", "enabled"}
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValidationError("Неизвестные поля автоматизации", details={"fields": unknown})
        raw_name = payload.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValidationError("Укажите название автоматизации", details={"field": "name"})
        raw_trigger = payload.get("trigger_event")
        if not isinstance(raw_trigger, str) or not raw_trigger.strip():
            raise ValidationError("Укажите событие-триггер", details={"field": "trigger_event"})
        conditions = _validate_conditions(payload.get("conditions"))
        actions = _validate_actions(payload.get("actions"))
        automation = Automation(
            tenant_id=principal.tenant_id,
            name=raw_name.strip()[:200],
            description=payload.get("description") if isinstance(payload.get("description"), str) else None,
            trigger_event=raw_trigger.strip()[:120],
            conditions=conditions,
            actions=actions,
            enabled=bool(payload.get("enabled", True)),
            created_by=principal.actor_id,
        )
        session.add(automation)
        await session.flush()
        response = _serialize_automation(automation)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.automation.create",
            target=f"crm_automation:{automation.id}",
            details={"trigger_event": automation.trigger_event, "actions": len(actions)},
        )
        return response, str(automation.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.automations.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_automation",
        operation="crm.automation.create",
        target="crm_automation:new",
        action=action,
    )


async def update_automation(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    automation_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        automation = await get_automation(session, automation_id)
        allowed = {"name", "description", "trigger_event", "conditions", "actions", "enabled"}
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValidationError("Неизвестные поля автоматизации", details={"fields": unknown})
        if "name" in payload:
            raw_name = payload.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise ValidationError("Укажите название автоматизации", details={"field": "name"})
            automation.name = raw_name.strip()[:200]
        if "description" in payload:
            raw_description = payload.get("description")
            automation.description = raw_description if isinstance(raw_description, str) else None
        if "trigger_event" in payload:
            raw_trigger = payload.get("trigger_event")
            if not isinstance(raw_trigger, str) or not raw_trigger.strip():
                raise ValidationError("Укажите событие-триггер", details={"field": "trigger_event"})
            automation.trigger_event = raw_trigger.strip()[:120]
        if "conditions" in payload:
            automation.conditions = _validate_conditions(payload.get("conditions"))
        if "actions" in payload:
            automation.actions = _validate_actions(payload.get("actions"))
        if "enabled" in payload:
            automation.enabled = bool(payload.get("enabled"))
        automation.updated_at = utcnow()
        await session.flush()
        response = _serialize_automation(automation)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.automation.update",
            target=f"crm_automation:{automation.id}",
            details={"fields": sorted(payload)},
        )
        return response, str(automation.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.automations.update",
        idempotency_key=idempotency_key,
        payload={"automation_id": automation_id, "data": payload},
        resource_type="crm_automation",
        operation="crm.automation.update",
        target=f"crm_automation:{automation_id}",
        action=action,
    )


async def delete_automation(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    automation_id: int,
) -> dict[str, Any]:
    automation = await get_automation(session, automation_id)
    await session.delete(automation)
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.automation.delete",
        target=f"crm_automation:{automation_id}",
    )
    await session.commit()
    return {"deleted": True, "id": automation_id}


async def list_automations(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    trigger_event: str | None = None,
    enabled: bool | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(Automation)
    if trigger_event:
        statement = statement.where(Automation.trigger_event == trigger_event)
    if enabled is not None:
        statement = statement.where(Automation.enabled.is_(enabled))
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Automation.id,
        secret="crm-automations",
        scope="crm.automations.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [_serialize_automation(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def get_automation_payload(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    automation_id: int,
) -> dict[str, Any]:
    return _serialize_automation(await get_automation(session, automation_id))


async def list_automation_runs(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    automation_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(AutomationRun)
    if automation_id is not None:
        statement = statement.where(AutomationRun.automation_id == automation_id)
    if status is not None:
        if status not in RUN_STATUSES:
            raise ValidationError(
                "Неизвестный статус запуска",
                details={"status": status, "available": sorted(RUN_STATUSES)},
            )
        statement = statement.where(AutomationRun.status == status)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=AutomationRun.id,
        secret="crm-automation-runs",
        scope="crm.automations.runs",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [_serialize_run(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def mark_all_notifications_read(
    session: AsyncSession,
    _ctx: AppContext,
    principal: Principal,
) -> dict[str, Any]:
    recipient = principal.email or principal.actor_id
    result = await session.execute(
        update(Notification)
        .where(
            func.lower(Notification.recipient) == recipient.lower(),
            Notification.read_at.is_(None),
        )
        .values(read_at=utcnow()),
    )
    await session.commit()
    return {"marked": int(getattr(result, "rowcount", 0) or 0), "recipient": recipient}
