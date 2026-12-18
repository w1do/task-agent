from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import (
    InvalidReference,
    InvalidStageTransition,
    LostReasonRequired,
    NotFound,
    RecordInUse,
    StageRequiredFields,
    ValidationError,
)
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import DEFAULT_TENANT_ID
from crm_domain import events, hooks
from crm_domain.common import (
    DEFAULT_CURRENCY,
    clean_mapping,
    clean_tags,
    iso,
    lower_column,
    module_enabled,
    paginate,
    run_idempotent,
    tag_condition,
)
from crm_domain.contacts import service as contacts_service
from crm_domain.deals.models import Deal, DealStageHistory
from crm_domain.pipelines import service as pipeline_service
from crm_domain.pipelines.models import Pipeline, Stage

DEAL_FIELDS = frozenset(
    {
        "title",
        "description",
        "pipeline_id",
        "stage_id",
        "contact_id",
        "company_id",
        "amount",
        "amount_minor",
        "currency",
        "external_id",
        "owner",
        "tags",
        "custom_fields",
    },
)
DEAL_UPDATE_FIELDS = DEAL_FIELDS - {"pipeline_id", "stage_id"}
STAGE_KINDS = frozenset({"open", "won", "lost"})
CURRENCY_LENGTH = 3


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


def _amount(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            "Сумма сделки должна быть целым числом в минорных единицах",
            details={"field": "amount_minor"},
        )
    if value < 0:
        raise ValidationError(
            "Сумма сделки не может быть отрицательной",
            details={"field": "amount_minor"},
        )
    return value


def _currency(value: Any) -> str:
    if value is None:
        return DEFAULT_CURRENCY
    if not isinstance(value, str) or len(value.strip()) != CURRENCY_LENGTH:
        raise ValidationError(
            "Валюта должна быть кодом ISO из трёх букв",
            details={"field": "currency"},
        )
    cleaned = value.strip().upper()
    if not cleaned.isalpha():
        raise ValidationError(
            "Валюта должна быть кодом ISO из трёх букв",
            details={"field": "currency"},
        )
    return cleaned


def serialize_deal(deal: Deal) -> dict[str, Any]:
    return {
        "id": deal.id,
        "title": deal.title,
        "description": deal.description,
        "pipeline_id": deal.pipeline_id,
        "stage_id": deal.stage_id,
        "contact_id": deal.contact_id,
        "company_id": deal.company_id,
        "amount_minor": deal.amount_minor,
        "amount": deal.amount_minor,
        "currency": deal.currency,
        "external_id": deal.external_id,
        "owner": deal.owner,
        "status": deal.status,
        "lost_reason": deal.lost_reason,
        "stage_entered_at": iso(deal.stage_entered_at),
        "closed_at": iso(deal.closed_at),
        "won_at": iso(deal.won_at),
        "lost_at": iso(deal.lost_at),
        "tags": list(deal.tags or []),
        "custom_fields": dict(deal.custom_fields or {}),
        "created_at": iso(deal.created_at),
        "updated_at": iso(deal.updated_at),
        "deleted_at": iso(deal.deleted_at),
        "deleted_by": deal.deleted_by,
    }


def serialize_history(entry: DealStageHistory) -> dict[str, Any]:
    return {
        "id": entry.id,
        "deal_id": entry.deal_id,
        "pipeline_id": entry.pipeline_id,
        "from_stage_id": entry.from_stage_id,
        "to_stage_id": entry.to_stage_id,
        "from_stage_name": entry.from_stage_name,
        "to_stage_name": entry.to_stage_name,
        "duration_seconds": entry.duration_seconds,
        "changed_by": entry.changed_by,
        "lost_reason": entry.lost_reason,
        "changed_at": iso(entry.changed_at),
    }


def _required_field_value(
    deal: Deal,
    field: str,
    lost_reason: str | None,
) -> Any:
    if field in {"amount", "amount_minor"}:
        return deal.amount_minor if deal.amount_minor not in (None, 0) else None
    if field == "lost_reason":
        return lost_reason
    if field == "contact_id":
        return deal.contact_id
    if field == "company_id":
        return deal.company_id
    if field == "title":
        return deal.title
    if field == "currency":
        return deal.currency
    if field == "owner":
        return deal.owner
    if field == "description":
        return deal.description
    return (deal.custom_fields or {}).get(field)


def _check_stage_fields(deal: Deal, stage: Stage, lost_reason: str | None) -> None:
    required = list(stage.required_fields or [])
    missing = [
        field for field in required if _required_field_value(deal, field, lost_reason) in (None, "", [], {})
    ]
    if missing:
        raise StageRequiredFields(
            "Не заполнены обязательные поля стадии",
            details={"stage_id": stage.id, "fields": missing},
        )


def _apply_deal_values(
    deal: Deal,
    payload: dict[str, Any],
    *,
    creating: bool,
) -> None:
    allowed = DEAL_FIELDS if creating else DEAL_UPDATE_FIELDS
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValidationError("Неизвестные поля сделки", details={"fields": unknown})
    if creating or "title" in payload:
        deal.title = _text(payload.get("title"), "title", max_length=300, required=True) or ""
    if creating or "description" in payload:
        deal.description = _text(payload.get("description"), "description", max_length=5000)
    if creating or "contact_id" in payload:
        deal.contact_id = _optional_id(payload.get("contact_id"), "contact_id")
    if creating or "company_id" in payload:
        deal.company_id = _optional_id(payload.get("company_id"), "company_id")
    if "amount_minor" in payload or "amount" in payload:
        raw_amount = payload.get("amount_minor", payload.get("amount"))
        deal.amount_minor = _amount(raw_amount)
    elif creating:
        deal.amount_minor = 0
    if creating or "currency" in payload:
        deal.currency = _currency(payload.get("currency"))
    if creating or "external_id" in payload:
        deal.external_id = _text(payload.get("external_id"), "external_id", max_length=200)
    if creating or "owner" in payload:
        deal.owner = _text(payload.get("owner"), "owner", max_length=200)
    if creating or "tags" in payload:
        deal.tags = clean_tags(payload.get("tags"))
    if creating or "custom_fields" in payload:
        deal.custom_fields = clean_mapping(payload.get("custom_fields"), "custom_fields")


async def get_deal(session: AsyncSession, deal_id: int, *, include_deleted: bool = False) -> Deal:
    deal = await session.get(Deal, deal_id)
    if deal is None or (deal.deleted_at is not None and not include_deleted):
        raise NotFound(f"Сделка {deal_id} не найдена", details={"deal_id": deal_id})
    return deal


async def ensure_deal_exists(session: AsyncSession, deal_id: int | None) -> None:
    if deal_id is None:
        return
    deal = await session.get(Deal, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise InvalidReference(
            f"Сделка {deal_id} не найдена",
            details={"field": "deal_id", "deal_id": deal_id},
        )


async def _deal_delete_guard(
    session: AsyncSession,
    ctx: AppContext,
    entity_type: str,
    entity_id: int,
) -> None:
    if not module_enabled(ctx, "crm_deals"):
        return
    statement = select(Deal.id).where(Deal.deleted_at.is_(None))
    if entity_type == "contact":
        statement = statement.where(Deal.contact_id == entity_id)
    elif entity_type == "company":
        statement = statement.where(Deal.company_id == entity_id)
    elif entity_type == "pipeline":
        statement = statement.where(Deal.pipeline_id == entity_id)
    elif entity_type == "stage":
        statement = statement.where(Deal.stage_id == entity_id)
    else:
        return
    existing = await session.scalar(statement.limit(1))
    if existing is not None:
        raise RecordInUse(
            "Есть сделки, ссылающиеся на объект",
            details={"entity_type": entity_type, "entity_id": entity_id, "deal_id": existing},
        )


hooks.register_delete_guard(_deal_delete_guard)


def _stage_snapshot(stage: Stage) -> dict[str, int]:
    return {"order": stage.order, "id": stage.id, "kind_rank": 0}


def _next_auto_stage(stages: list[Stage], current: Stage) -> Stage | None:
    ordered = sorted(stages, key=lambda item: (item.order, item.id))
    position = next((index for index, item in enumerate(ordered) if item.id == current.id), None)
    if position is None or position + 1 >= len(ordered):
        return None
    return ordered[position + 1]


def _transition_allowed(
    pipeline: Pipeline,
    stages: list[Stage],
    current: Stage,
    target: Stage,
) -> bool:
    if pipeline.auto_transitions:
        candidate = _next_auto_stage(stages, current)
        if target.kind == "lost" and current.kind != "lost":
            return True
        return candidate is not None and candidate.id == target.id
    return any(
        item.get("from_stage_id") == current.id and item.get("to_stage_id") == target.id
        for item in (pipeline.transitions or [])
    )


def _allowed_target_ids(pipeline: Pipeline, stages: list[Stage], current: Stage) -> list[int]:
    if pipeline.auto_transitions:
        result: list[int] = []
        candidate = _next_auto_stage(stages, current)
        if candidate is not None:
            result.append(candidate.id)
        for stage in stages:
            if stage.kind == "lost" and current.kind != "lost" and stage.id not in result:
                result.append(stage.id)
        return result
    return [
        int(item["to_stage_id"])
        for item in (pipeline.transitions or [])
        if item.get("from_stage_id") == current.id and isinstance(item.get("to_stage_id"), int)
    ]


def _set_stage_status(deal: Deal, stage: Stage, now: datetime) -> None:
    deal.stage_id = stage.id
    deal.stage_entered_at = now
    if stage.kind == "won":
        deal.status = "won"
        deal.won_at = now
        deal.lost_at = None
        deal.lost_reason = None
        deal.closed_at = now
    elif stage.kind == "lost":
        deal.status = "lost"
        deal.lost_at = now
        deal.won_at = None
        deal.closed_at = now
    else:
        deal.status = "open"
        deal.won_at = None
        deal.lost_at = None
        deal.closed_at = None


async def _record_history(
    session: AsyncSession,
    *,
    deal: Deal,
    pipeline_id: int,
    from_stage: Stage | None,
    to_stage: Stage,
    duration_seconds: int | None,
    changed_by: str | None,
    lost_reason: str | None,
    now: datetime,
) -> DealStageHistory:
    entry = DealStageHistory(
        tenant_id=deal.tenant_id,
        deal_id=deal.id,
        pipeline_id=pipeline_id,
        from_stage_id=from_stage.id if from_stage is not None else None,
        to_stage_id=to_stage.id,
        from_stage_name=from_stage.name if from_stage is not None else None,
        to_stage_name=to_stage.name,
        duration_seconds=duration_seconds,
        changed_by=changed_by,
        lost_reason=lost_reason,
        changed_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def list_deals(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    q: str | None = None,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    contact_id: int | None = None,
    company_id: int | None = None,
    owner: str | None = None,
    status: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    statement = select(Deal)
    if trash:
        statement = statement.where(Deal.deleted_at.is_not(None))
    else:
        statement = statement.where(Deal.deleted_at.is_(None))
    if q:
        pattern = f"%{contacts_service._escape(q).lower()}%"
        statement = statement.where(
            or_(
                lower_column(session, Deal.title).like(pattern, escape="\\"),
                lower_column(session, Deal.description).like(pattern, escape="\\"),
            ),
        )
    if pipeline_id is not None:
        statement = statement.where(Deal.pipeline_id == pipeline_id)
    if stage_id is not None:
        statement = statement.where(Deal.stage_id == stage_id)
    if contact_id is not None:
        statement = statement.where(Deal.contact_id == contact_id)
    if company_id is not None:
        statement = statement.where(Deal.company_id == company_id)
    if owner:
        statement = statement.where(Deal.owner == owner)
    if status:
        if status not in {"open", "won", "lost"}:
            raise ValidationError(
                "Недопустимый статус сделки",
                details={"status": status, "available": ["open", "won", "lost"]},
            )
        statement = statement.where(Deal.status == status)
    if tag:
        statement = statement.where(tag_condition(Deal.tags, tag))
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Deal.id,
        secret="crm-deals",
        scope="crm.deals.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_deal(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def create_deal(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        raw_stage_id = _optional_id(payload.get("stage_id"), "stage_id")
        raw_pipeline_id = _optional_id(payload.get("pipeline_id"), "pipeline_id")
        pipeline: Pipeline
        stage: Stage
        if raw_stage_id is not None:
            stage = await pipeline_service.get_stage(session, raw_stage_id)
            pipeline = await pipeline_service.get_pipeline(session, stage.pipeline_id)
            if raw_pipeline_id is not None and raw_pipeline_id != pipeline.id:
                raise ValidationError(
                    "Стадия не принадлежит выбранной воронке",
                    details={"pipeline_id": raw_pipeline_id, "stage_id": raw_stage_id},
                )
        elif raw_pipeline_id is not None:
            pipeline = await pipeline_service.get_pipeline(session, raw_pipeline_id)
            stages = sorted(pipeline.stages, key=lambda item: (item.order, item.id))
            if not stages:
                raise ValidationError(
                    "В воронке нет стадий",
                    details={"pipeline_id": pipeline.id},
                )
            stage = stages[0]
        else:
            pipeline = await pipeline_service.ensure_default_pipeline(
                session,
                principal.tenant_id or DEFAULT_TENANT_ID,
            )
            stages = sorted(pipeline.stages, key=lambda item: (item.order, item.id))
            if not stages:
                raise ValidationError(
                    "В воронке по умолчанию нет стадий",
                    details={"pipeline_id": pipeline.id},
                )
            stage = stages[0]
        clean_payload = {
            key: value
            for key, value in payload.items()
            if key not in {"pipeline_id", "stage_id"}
        }
        deal = Deal(
            tenant_id=principal.tenant_id,
            pipeline_id=pipeline.id,
            stage_id=stage.id,
            status="open",
        )
        _apply_deal_values(deal, clean_payload, creating=True)
        if deal.owner is None:
            deal.owner = principal.email or principal.actor_id
        await contacts_service.ensure_contact_exists(session, deal.contact_id)
        await contacts_service.ensure_company_exists(session, deal.company_id)
        now = utcnow()
        deal.stage_entered_at = now
        _set_stage_status(deal, stage, now)
        _check_stage_fields(deal, stage, None)
        session.add(deal)
        await session.flush()
        await _record_history(
            session,
            deal=deal,
            pipeline_id=pipeline.id,
            from_stage=None,
            to_stage=stage,
            duration_seconds=None,
            changed_by=principal.actor_id,
            lost_reason=None,
            now=now,
        )
        response = serialize_deal(deal)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.deal.create",
            target=f"crm_deal:{deal.id}",
            details={"deal": response},
        )
        await events.emit(
            session,
            ctx,
            principal,
            "deal.created",
            {
                "entity_type": "deal",
                "entity_id": deal.id,
                "title": "Сделка создана",
                "data": {"deal_id": deal.id, "stage_id": stage.id},
            },
        )
        return response, str(deal.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.deals.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_deal",
        operation="crm.deal.create",
        target="crm_deal:new",
        action=action,
    )


async def update_deal(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    deal_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        deal = await get_deal(session, deal_id)
        before = serialize_deal(deal)
        _apply_deal_values(deal, payload, creating=False)
        await contacts_service.ensure_contact_exists(session, deal.contact_id)
        await contacts_service.ensure_company_exists(session, deal.company_id)
        stage = await pipeline_service.get_stage(session, deal.stage_id)
        _check_stage_fields(deal, stage, deal.lost_reason)
        deal.updated_at = utcnow()
        await session.flush()
        response = serialize_deal(deal)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.deal.update",
            target=f"crm_deal:{deal.id}",
            details=audit.record_diff(before, response),
        )
        await events.emit(
            session,
            ctx,
            principal,
            "deal.updated",
            {
                "entity_type": "deal",
                "entity_id": deal.id,
                "title": "Сделка изменена",
                "data": audit.record_diff(before, response),
            },
        )
        return response, str(deal.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.deals.update",
        idempotency_key=idempotency_key,
        payload={"deal_id": deal_id, "data": payload},
        resource_type="crm_deal",
        operation="crm.deal.update",
        target=f"crm_deal:{deal_id}",
        action=action,
    )


async def delete_deal(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    deal_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        deal = await get_deal(session, deal_id)
        deal.deleted_at = utcnow()
        deal.deleted_by = principal.actor_id
        deal.updated_at = utcnow()
        await session.flush()
        response = {"deleted": True, "id": deal_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.deal.delete",
            target=f"crm_deal:{deal_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "deal.deleted",
            {
                "entity_type": "deal",
                "entity_id": deal_id,
                "title": "Сделка удалена",
                "data": {"deal_id": deal_id},
            },
        )
        return response, str(deal_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.deals.delete",
        idempotency_key=idempotency_key,
        payload={"deal_id": deal_id},
        resource_type="crm_deal",
        operation="crm.deal.delete",
        target=f"crm_deal:{deal_id}",
        action=action,
    )


async def restore_deal(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    deal_id: int,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        deal = await get_deal(session, deal_id, include_deleted=True)
        if deal.deleted_at is None:
            return serialize_deal(deal), str(deal.id)
        deal.deleted_at = None
        deal.deleted_by = None
        deal.updated_at = utcnow()
        await session.flush()
        response = serialize_deal(deal)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.deal.restore",
            target=f"crm_deal:{deal_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "deal.restored",
            {
                "entity_type": "deal",
                "entity_id": deal_id,
                "title": "Сделка восстановлена",
                "data": {"deal_id": deal_id},
            },
        )
        return response, str(deal.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.deals.restore",
        idempotency_key=None,
        payload={"deal_id": deal_id},
        resource_type="crm_deal",
        operation="crm.deal.restore",
        target=f"crm_deal:{deal_id}",
        action=action,
    )


async def change_deal_stage(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    deal_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        deal = await get_deal(session, deal_id)
        before = serialize_deal(deal)
        raw_stage_id = payload.get("stage_id", payload.get("to_stage_id"))
        if not isinstance(raw_stage_id, int) or isinstance(raw_stage_id, bool):
            raise ValidationError(
                "Укажите целевую стадию stage_id",
                details={"field": "stage_id"},
            )
        raw_lost_reason = payload.get("lost_reason")
        if raw_lost_reason is not None and not isinstance(raw_lost_reason, str):
            raise ValidationError("Причина проигрыша должна быть строкой", details={"field": "lost_reason"})
        lost_reason = raw_lost_reason.strip() if isinstance(raw_lost_reason, str) else None
        target = await pipeline_service.get_stage(session, raw_stage_id)
        pipeline = await pipeline_service.get_pipeline(session, deal.pipeline_id)
        if target.pipeline_id != deal.pipeline_id:
            raise ValidationError(
                "Стадия принадлежит другой воронке",
                details={"pipeline_id": deal.pipeline_id, "stage_id": target.id},
            )
        current = await pipeline_service.get_stage(session, deal.stage_id)
        if target.id == current.id:
            return serialize_deal(deal), str(deal.id)
        stages = list(pipeline.stages)
        if not _transition_allowed(pipeline, stages, current, target):
            raise InvalidStageTransition(
                "Переход между стадиями запрещён правилами воронки",
                details={
                    "deal_id": deal.id,
                    "pipeline_id": pipeline.id,
                    "from_stage_id": current.id,
                    "to_stage_id": target.id,
                    "allowed": _allowed_target_ids(pipeline, stages, current),
                },
            )
        if target.kind == "lost":
            if not lost_reason:
                raise LostReasonRequired(
                    "Укажите причину проигрыша",
                    details={"deal_id": deal.id, "stage_id": target.id, "field": "lost_reason"},
                )
        else:
            lost_reason = None
        _check_stage_fields(deal, target, lost_reason)
        now = utcnow()
        previous_entered = deal.stage_entered_at or deal.created_at or now
        duration = max(int((now - previous_entered).total_seconds()), 0)
        _set_stage_status(deal, target, now)
        if target.kind == "lost":
            deal.lost_reason = lost_reason
        deal.updated_at = now
        await session.flush()
        history = await _record_history(
            session,
            deal=deal,
            pipeline_id=pipeline.id,
            from_stage=current,
            to_stage=target,
            duration_seconds=duration,
            changed_by=principal.actor_id,
            lost_reason=lost_reason,
            now=now,
        )
        response = serialize_deal(deal)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.deal.stage_change",
            target=f"crm_deal:{deal.id}",
            details={
                "from_stage_id": current.id,
                "to_stage_id": target.id,
                "from_stage_name": current.name,
                "to_stage_name": target.name,
                "duration_seconds": duration,
                "lost_reason": lost_reason,
            },
        )
        await events.emit(
            session,
            ctx,
            principal,
            "deal.stage_changed",
            {
                "entity_type": "deal",
                "entity_id": deal.id,
                "title": f"Стадия сделки: {current.name} → {target.name}",
                "data": {
                    "deal_id": deal.id,
                    "pipeline_id": pipeline.id,
                    "from_stage_id": current.id,
                    "to_stage_id": target.id,
                    "from_stage_name": current.name,
                    "to_stage_name": target.name,
                    "lost_reason": lost_reason,
                    "history_id": history.id,
                    "diff": audit.record_diff(before, response),
                },
            },
        )
        return response, str(deal.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.deals.stage",
        idempotency_key=idempotency_key,
        payload={"deal_id": deal_id, "data": payload},
        resource_type="crm_deal",
        operation="crm.deal.stage_change",
        target=f"crm_deal:{deal_id}",
        action=action,
    )


async def deal_stage_history(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    deal_id: int,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    deal = await get_deal(session, deal_id, include_deleted=True)
    statement = select(DealStageHistory).where(DealStageHistory.deal_id == deal.id)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=DealStageHistory.id,
        secret="crm-deal-history",
        scope="crm.deals.history",
        cursor=cursor,
        limit=limit,
    )
    return {
        "deal_id": deal.id,
        "items": [serialize_history(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def aggregate_deals(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    owner: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    del ctx, principal
    from sqlalchemy import func as sql_func

    amount_sum = sql_func.coalesce(sql_func.sum(Deal.amount_minor), 0)
    statement = select(Deal.status, sql_func.count(Deal.id), amount_sum)
    statement = statement.where(Deal.deleted_at.is_(None))
    if pipeline_id is not None:
        statement = statement.where(Deal.pipeline_id == pipeline_id)
    if stage_id is not None:
        statement = statement.where(Deal.stage_id == stage_id)
    if owner:
        statement = statement.where(Deal.owner == owner)
    if status:
        statement = statement.where(Deal.status == status)
    statement = statement.group_by(Deal.status)
    rows = (await session.execute(statement)).all()
    items: list[dict[str, Any]] = [
        {"status": str(row[0]), "count": int(row[1]), "amount_minor": int(row[2])}
        for row in rows
    ]
    total_count = sum(item["count"] for item in items)
    total_amount = sum(item["amount_minor"] for item in items)
    return {
        "items": items,
        "count": total_count,
        "amount_minor": total_amount,
        "currency": DEFAULT_CURRENCY,
    }
