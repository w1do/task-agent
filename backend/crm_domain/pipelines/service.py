from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import DEFAULT_TENANT_ID, set_session_tenant
from crm_domain import hooks
from crm_domain.common import iso, paginate, run_idempotent
from crm_domain.pipelines.models import Pipeline, Stage

STAGE_KINDS = frozenset({"open", "won", "lost"})
DEFAULT_STAGES: tuple[tuple[str, str, int], ...] = (
    ("Новая", "open", 10),
    ("В работе", "open", 50),
    ("Оплачена", "won", 100),
    ("Проиграна", "lost", 0),
)


def _pipeline_fields() -> frozenset[str]:
    return frozenset({"name", "description", "is_default", "transitions", "auto_transitions"})


def _stage_fields() -> frozenset[str]:
    return frozenset({"name", "order", "kind", "probability", "required_fields"})


def serialize_stage(stage: Stage) -> dict[str, Any]:
    return {
        "id": stage.id,
        "pipeline_id": stage.pipeline_id,
        "name": stage.name,
        "order": stage.order,
        "kind": stage.kind,
        "probability": stage.probability,
        "required_fields": list(stage.required_fields or []),
        "created_at": iso(stage.created_at),
        "updated_at": iso(stage.updated_at),
    }


def serialize_pipeline(pipeline: Pipeline) -> dict[str, Any]:
    stages = sorted(pipeline.stages, key=lambda item: (item.order, item.id))
    return {
        "id": pipeline.id,
        "name": pipeline.name,
        "description": pipeline.description,
        "is_default": pipeline.is_default,
        "transitions": [dict(item) for item in (pipeline.transitions or [])],
        "auto_transitions": pipeline.auto_transitions,
        "stages": [serialize_stage(stage) for stage in stages],
        "created_at": iso(pipeline.created_at),
        "updated_at": iso(pipeline.updated_at),
        "deleted_at": iso(pipeline.deleted_at),
    }


def _required_text(value: Any, field: str, *, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Поле «{field}» обязательно", details={"field": field})
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Поле «{field}» длиннее {max_length} символов",
            details={"field": field, "max_length": max_length},
        )
    return cleaned


def _optional_text(value: Any, field: str, *, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"Поле «{field}» должно быть строкой", details={"field": field})
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Поле «{field}» длиннее {max_length} символов",
            details={"field": field, "max_length": max_length},
        )
    return cleaned


def _validate_kind(value: Any) -> str:
    if not isinstance(value, str) or value not in STAGE_KINDS:
        raise ValidationError(
            "Недопустимый тип стадии",
            details={"field": "kind", "available": sorted(STAGE_KINDS)},
        )
    return value


def _validate_probability(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 100:
        raise ValidationError(
            "Вероятность стадии должна быть целым числом от 0 до 100",
            details={"field": "probability"},
        )
    return value


def _validate_required_fields(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValidationError(
            "Обязательные поля стадии должны быть списком строк",
            details={"field": "required_fields"},
        )
    result: list[str] = []
    for item in value:
        cleaned = item.strip()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def _normalize_transitions(
    raw: Any,
    stages: list[Stage],
) -> list[dict[str, int]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValidationError(
            "Переходы воронки должны быть списком",
            details={"field": "transitions"},
        )
    stage_ids = {stage.id for stage in stages}
    transitions: list[dict[str, int]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(
                "Переход воронки должен быть объектом",
                details={"index": index},
            )
        raw_from = item.get("from", item.get("from_stage_id"))
        raw_to = item.get("to", item.get("to_stage_id"))
        if not isinstance(raw_from, int) or isinstance(raw_from, bool):
            raise ValidationError(
                "У перехода не указана исходная стадия",
                details={"index": index, "field": "from"},
            )
        if not isinstance(raw_to, int) or isinstance(raw_to, bool):
            raise ValidationError(
                "У перехода не указана целевая стадия",
                details={"index": index, "field": "to"},
            )
        if raw_from not in stage_ids or raw_to not in stage_ids:
            raise ValidationError(
                "Переход ссылается на стадию другой воронки",
                details={"index": index, "from": raw_from, "to": raw_to},
            )
        if raw_from == raw_to:
            raise ValidationError(
                "Переход не может вести в ту же стадию",
                details={"index": index, "stage_id": raw_from},
            )
        entry = {"from_stage_id": raw_from, "to_stage_id": raw_to}
        if entry not in transitions:
            transitions.append(entry)
    return transitions


def _auto_transitions(stages: list[Stage]) -> list[dict[str, int]]:
    ordered = sorted(stages, key=lambda item: (item.order, item.id))
    transitions: list[dict[str, int]] = []
    for index, stage in enumerate(ordered):
        if index + 1 < len(ordered):
            transitions.append(
                {"from_stage_id": stage.id, "to_stage_id": ordered[index + 1].id},
            )
        if stage.kind != "lost":
            for target in ordered:
                if target.kind == "lost" and target.id != stage.id:
                    entry = {"from_stage_id": stage.id, "to_stage_id": target.id}
                    if entry not in transitions:
                        transitions.append(entry)
    return transitions


async def ensure_default_pipeline(session: AsyncSession, tenant_id: int = DEFAULT_TENANT_ID) -> Pipeline:
    pipeline = await session.scalar(
        select(Pipeline)
        .where(Pipeline.deleted_at.is_(None), Pipeline.is_default.is_(True))
        .order_by(Pipeline.id)
        .limit(1),
    )
    if pipeline is not None:
        return pipeline
    existing = await session.scalar(
        select(Pipeline).where(Pipeline.deleted_at.is_(None)).order_by(Pipeline.id).limit(1),
    )
    if existing is not None:
        existing.is_default = True
        await session.flush()
        return existing
    pipeline = Pipeline(
        tenant_id=tenant_id,
        name="Основная воронка",
        description="Воронка продаж по умолчанию",
        is_default=True,
        auto_transitions=True,
        transitions=[],
    )
    session.add(pipeline)
    await session.flush()
    for index, (name, kind, probability) in enumerate(DEFAULT_STAGES):
        session.add(
            Stage(
                tenant_id=tenant_id,
                pipeline_id=pipeline.id,
                name=name,
                order=index,
                kind=kind,
                probability=probability,
                required_fields=[],
            ),
        )
    await session.flush()
    await session.refresh(pipeline, attribute_names=["stages"])
    return pipeline


async def ensure_default_pipeline_startup(ctx: AppContext) -> None:
    async with ctx.session_factory() as session:
        set_session_tenant(session, DEFAULT_TENANT_ID)
        pipeline = await ensure_default_pipeline(session, DEFAULT_TENANT_ID)
        del pipeline
        await session.commit()


async def get_pipeline(
    session: AsyncSession,
    pipeline_id: int,
    *,
    include_deleted: bool = False,
) -> Pipeline:
    pipeline = await session.get(Pipeline, pipeline_id)
    if pipeline is None or (pipeline.deleted_at is not None and not include_deleted):
        raise NotFound(f"Воронка {pipeline_id} не найдена", details={"pipeline_id": pipeline_id})
    return pipeline


async def get_stage(session: AsyncSession, stage_id: int) -> Stage:
    stage = await session.get(Stage, stage_id)
    if stage is None:
        raise NotFound(f"Стадия {stage_id} не найдена", details={"stage_id": stage_id})
    return stage


async def list_pipelines(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    cursor: str | None = None,
    limit: int = 50,
    trash: bool = False,
) -> dict[str, Any]:
    del ctx, principal
    if not trash:
        await ensure_default_pipeline(session)
    statement = select(Pipeline)
    if trash:
        statement = statement.where(Pipeline.deleted_at.is_not(None))
    else:
        statement = statement.where(Pipeline.deleted_at.is_(None))
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Pipeline.id,
        secret="crm-pipelines",
        scope="crm.pipelines.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_pipeline(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def create_pipeline(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        unknown = sorted(set(payload) - _pipeline_fields() - {"stages"})
        if unknown:
            raise ValidationError(
                "Неизвестные поля воронки",
                details={"fields": unknown},
            )
        name = _required_text(payload.get("name"), "name", max_length=200)
        description = _optional_text(payload.get("description"), "description", max_length=5000)
        is_default = bool(payload.get("is_default", False))
        raw_stages = payload.get("stages") or []
        if not isinstance(raw_stages, list):
            raise ValidationError("Стадии воронки должны быть списком", details={"field": "stages"})
        if is_default:
            existing_defaults = list(
                (await session.scalars(
                    select(Pipeline).where(Pipeline.is_default.is_(True), Pipeline.deleted_at.is_(None)),
                )).all(),
            )
            for item in existing_defaults:
                item.is_default = False
        pipeline = Pipeline(
            tenant_id=principal.tenant_id,
            name=name,
            description=description,
            is_default=is_default,
            transitions=[],
            auto_transitions=True,
        )
        session.add(pipeline)
        await session.flush()
        for index, raw_stage in enumerate(raw_stages):
            if not isinstance(raw_stage, dict):
                raise ValidationError(
                    "Стадия воронки должна быть объектом",
                    details={"index": index},
                )
            stage = Stage(
                tenant_id=principal.tenant_id,
                pipeline_id=pipeline.id,
                name=_required_text(raw_stage.get("name"), "name", max_length=200),
                order=int(raw_stage.get("order", index)),
                kind=_validate_kind(raw_stage.get("kind", "open")),
                probability=_validate_probability(raw_stage.get("probability", 0)),
                required_fields=_validate_required_fields(raw_stage.get("required_fields")),
            )
            session.add(stage)
        await session.flush()
        await session.refresh(pipeline, attribute_names=["stages"])
        if "transitions" in payload:
            pipeline.transitions = _normalize_transitions(payload.get("transitions"), list(pipeline.stages))
            pipeline.auto_transitions = bool(payload.get("auto_transitions", False))
        elif payload.get("auto_transitions") is False:
            pipeline.auto_transitions = False
        else:
            pipeline.auto_transitions = True
        pipeline.updated_at = utcnow()
        await session.flush()
        response = serialize_pipeline(pipeline)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.pipeline.create",
            target=f"crm_pipeline:{pipeline.id}",
            details={"pipeline": response},
        )
        return response, str(pipeline.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.pipelines.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_pipeline",
        operation="crm.pipeline.create",
        target="crm_pipeline:new",
        action=action,
    )


async def update_pipeline(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    pipeline_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        pipeline = await get_pipeline(session, pipeline_id)
        before = serialize_pipeline(pipeline)
        unknown = sorted(set(payload) - _pipeline_fields())
        if unknown:
            raise ValidationError("Неизвестные поля воронки", details={"fields": unknown})
        if "name" in payload:
            pipeline.name = _required_text(payload.get("name"), "name", max_length=200)
        if "description" in payload:
            pipeline.description = _optional_text(
                payload.get("description"),
                "description",
                max_length=5000,
            )
        if payload.get("is_default") is True:
            existing_defaults = list(
                (await session.scalars(
                    select(Pipeline).where(
                        Pipeline.is_default.is_(True),
                        Pipeline.deleted_at.is_(None),
                        Pipeline.id != pipeline.id,
                    ),
                )).all(),
            )
            for item in existing_defaults:
                item.is_default = False
            pipeline.is_default = True
        if "transitions" in payload:
            pipeline.transitions = _normalize_transitions(payload.get("transitions"), list(pipeline.stages))
            pipeline.auto_transitions = bool(payload.get("auto_transitions", False))
        elif "auto_transitions" in payload:
            pipeline.auto_transitions = bool(payload.get("auto_transitions"))
            if pipeline.auto_transitions:
                pipeline.transitions = []
        pipeline.updated_at = utcnow()
        await session.flush()
        await session.refresh(pipeline, attribute_names=["stages"])
        response = serialize_pipeline(pipeline)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.pipeline.update",
            target=f"crm_pipeline:{pipeline.id}",
            details=audit.record_diff(before, response),
        )
        return response, str(pipeline.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.pipelines.update",
        idempotency_key=idempotency_key,
        payload={"pipeline_id": pipeline_id, "data": payload},
        resource_type="crm_pipeline",
        operation="crm.pipeline.update",
        target=f"crm_pipeline:{pipeline_id}",
        action=action,
    )


async def delete_pipeline(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    pipeline_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        pipeline = await get_pipeline(session, pipeline_id)
        await hooks.check_delete_guards(session, ctx, "pipeline", pipeline_id)
        pipeline.deleted_at = utcnow()
        pipeline.deleted_by = principal.actor_id
        pipeline.updated_at = utcnow()
        await session.flush()
        response = {"deleted": True, "id": pipeline_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.pipeline.delete",
            target=f"crm_pipeline:{pipeline_id}",
        )
        return response, str(pipeline_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.pipelines.delete",
        idempotency_key=idempotency_key,
        payload={"pipeline_id": pipeline_id},
        resource_type="crm_pipeline",
        operation="crm.pipeline.delete",
        target=f"crm_pipeline:{pipeline_id}",
        action=action,
    )


async def create_stage(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    pipeline_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        pipeline = await get_pipeline(session, pipeline_id)
        unknown = sorted(set(payload) - _stage_fields())
        if unknown:
            raise ValidationError("Неизвестные поля стадии", details={"fields": unknown})
        order = payload.get("order")
        if order is None:
            order = max((stage.order for stage in pipeline.stages), default=-1) + 1
        if not isinstance(order, int) or isinstance(order, bool):
            raise ValidationError("Порядок стадии должен быть целым числом", details={"field": "order"})
        stage = Stage(
            tenant_id=principal.tenant_id,
            pipeline_id=pipeline.id,
            name=_required_text(payload.get("name"), "name", max_length=200),
            order=order,
            kind=_validate_kind(payload.get("kind", "open")),
            probability=_validate_probability(payload.get("probability", 0)),
            required_fields=_validate_required_fields(payload.get("required_fields")),
        )
        session.add(stage)
        await session.flush()
        response = serialize_stage(stage)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.stage.create",
            target=f"crm_stage:{stage.id}",
            details={"stage": response},
        )
        return response, str(stage.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.stages.create",
        idempotency_key=idempotency_key,
        payload={"pipeline_id": pipeline_id, "data": payload},
        resource_type="crm_stage",
        operation="crm.stage.create",
        target=f"crm_pipeline:{pipeline_id}:stage",
        action=action,
    )


async def update_stage(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    stage_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        stage = await get_stage(session, stage_id)
        before = serialize_stage(stage)
        unknown = sorted(set(payload) - _stage_fields())
        if unknown:
            raise ValidationError("Неизвестные поля стадии", details={"fields": unknown})
        if "name" in payload:
            stage.name = _required_text(payload.get("name"), "name", max_length=200)
        if "order" in payload:
            order = payload.get("order")
            if not isinstance(order, int) or isinstance(order, bool):
                raise ValidationError("Порядок стадии должен быть целым числом", details={"field": "order"})
            stage.order = order
        if "kind" in payload:
            stage.kind = _validate_kind(payload.get("kind"))
        if "probability" in payload:
            stage.probability = _validate_probability(payload.get("probability"))
        if "required_fields" in payload:
            stage.required_fields = _validate_required_fields(payload.get("required_fields"))
        stage.updated_at = utcnow()
        await session.flush()
        response = serialize_stage(stage)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.stage.update",
            target=f"crm_stage:{stage.id}",
            details=audit.record_diff(before, response),
        )
        return response, str(stage.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.stages.update",
        idempotency_key=idempotency_key,
        payload={"stage_id": stage_id, "data": payload},
        resource_type="crm_stage",
        operation="crm.stage.update",
        target=f"crm_stage:{stage_id}",
        action=action,
    )


async def delete_stage(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    stage_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        stage = await get_stage(session, stage_id)
        await hooks.check_delete_guards(session, ctx, "stage", stage_id)
        pipeline = await get_pipeline(session, stage.pipeline_id, include_deleted=True)
        await session.delete(stage)
        await session.flush()
        pipeline.transitions = [
            entry
            for entry in (pipeline.transitions or [])
            if entry.get("from_stage_id") != stage_id and entry.get("to_stage_id") != stage_id
        ]
        await session.flush()
        response = {"deleted": True, "id": stage_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.stage.delete",
            target=f"crm_stage:{stage_id}",
            details={"pipeline_id": pipeline.id},
        )
        return response, str(stage_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.stages.delete",
        idempotency_key=idempotency_key,
        payload={"stage_id": stage_id},
        resource_type="crm_stage",
        operation="crm.stage.delete",
        target=f"crm_stage:{stage_id}",
        action=action,
    )


def allowed_transitions(pipeline: Pipeline, stages: list[Stage], current: Stage) -> list[dict[str, int]]:
    if pipeline.auto_transitions:
        return _auto_transitions(stages)
    return [dict(item) for item in (pipeline.transitions or [])]
