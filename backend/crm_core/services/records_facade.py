from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import (
    CrmError,
    IdempotencyConflict,
    ValidationError,
)
from ..models import Collection, Record, utcnow
from ..security import Principal
from . import access, audit, record_versions, relations
from . import collections as collections_service
from . import records as records_service
from .idempotency import (
    IdempotencyRecord,
    build_idempotency_record,
    canonical_hash,
    resolve_existing,
)

BULK_MODES = frozenset({"atomic", "partial"})


def _check_bulk_mode(mode: str) -> None:
    if mode not in BULK_MODES:
        raise ValidationError(
            f"Неизвестный режим bulk-операции «{mode}»",
            details={"mode": mode, "available": sorted(BULK_MODES)},
        )


def _check_bulk_limit(collection: Collection, count: int, limit: int) -> None:
    if count < 1:
        raise ValidationError(
            "Список записей пуст",
            details={"collection": collection.slug},
        )
    if count > limit:
        raise ValidationError(
            f"За одну операцию можно обработать не более {limit} записей",
            details={"collection": collection.slug, "limit": limit, "count": count},
        )


async def _with_idempotency(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    scope: str,
    idempotency_key: str | None,
    payload: Any,
    resource_type: str,
    operation: str,
    target: str,
    action: Callable[[], Awaitable[tuple[dict[str, Any], str | None]]],
) -> dict[str, Any]:
    if idempotency_key is None:
        response, _resource_id = await action()
        return response
    request_hash = canonical_hash(payload)
    existing = await session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope,
            IdempotencyRecord.idempotency_key == idempotency_key,
        ),
    )
    if existing is not None:
        try:
            return resolve_existing(
                existing,
                scope=scope,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
        except IdempotencyConflict as exc:
            await audit.record_failure(
                ctx,
                actor=principal.actor,
                operation=operation,
                target=target,
                reason=exc.message,
                details={"code": exc.code, "idempotency_key": idempotency_key, "scope": scope},
            )
            raise
    response, resource_id = await action()
    session.add(
        build_idempotency_record(
            scope=scope,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            resource_type=resource_type,
            resource_id=resource_id,
            response=response,
        ),
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == scope,
                IdempotencyRecord.idempotency_key == idempotency_key,
            ),
        )
        if existing is None:
            raise
        return resolve_existing(
            existing,
            scope=scope,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
    return response


async def create_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    payload: dict[str, Any],
    principal: Principal,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        record = await records_service.create_record(session, ctx, collection, payload, principal)
        response = (
            await records_service.serialize_records(
                session,
                ctx,
                collection,
                [record],
                principal=principal,
            )
        )[0]
        return response, str(record.id)

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.create:{collection.slug}",
        idempotency_key=idempotency_key,
        payload={"collection": collection.slug, "data": payload},
        resource_type="record",
        operation="record.create",
        target=f"collection:{collection.slug}",
        action=action,
    )


async def update_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_id: int,
    payload: dict[str, Any],
    principal: Principal,
    *,
    partial: bool = True,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        record = await records_service.get_record(session, collection, record_id)
        await access.ensure_record_allowed(
            session,
            ctx,
            principal,
            collection,
            record,
            operation="record.update",
            write=True,
        )
        record = await records_service.update_record(
            session,
            ctx,
            collection,
            record,
            payload,
            principal,
            partial=partial,
        )
        response = (
            await records_service.serialize_records(
                session,
                ctx,
                collection,
                [record],
                principal=principal,
            )
        )[0]
        return response, str(record.id)

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.update:{collection.slug}",
        idempotency_key=idempotency_key,
        payload={
            "collection": collection.slug,
            "record_id": record_id,
            "data": payload,
            "partial": partial,
        },
        resource_type="record",
        operation="record.update",
        target=f"collection:{collection.slug}:record:{record_id}",
        action=action,
    )


async def delete_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_id: int,
    principal: Principal,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        record = await records_service.get_record(session, collection, record_id)
        await access.ensure_record_allowed(
            session,
            ctx,
            principal,
            collection,
            record,
            operation="record.delete",
            write=True,
        )
        await records_service.delete_record(session, collection, record, principal)
        return {"deleted": True, "slug": collection.slug, "record_id": record_id}, str(record_id)

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.delete:{collection.slug}",
        idempotency_key=idempotency_key,
        payload={"collection": collection.slug, "record_id": record_id},
        resource_type="record",
        operation="record.delete",
        target=f"collection:{collection.slug}:record:{record_id}",
        action=action,
    )


async def _insert_record_no_commit(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    payload: dict[str, Any],
    principal: Principal,
) -> Record:
    allowed_write = await access.allowed_fields(session, principal, collection, write=True)
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    records_service._ensure_write_fields(payload, collection, allowed_write)
    values = records_service.validate_payload(collection, ctx.registry, payload, creating=True)
    await relations.validate_references(session, collection, values)
    await records_service.ensure_unique_values(session, collection, values)
    probe = Record(collection_id=collection.id, data=values, created_by=principal.actor_id)
    await records_service._ensure_record_row_access(
        session,
        ctx,
        principal,
        collection,
        probe,
        operation="record.create",
    )
    record = Record(
        collection_id=collection.id,
        data=values,
        schema_version=collection.schema_version,
        created_by=principal.actor_id,
    )
    session.add(record)
    await session.flush()
    await record_versions.append_version(
        session,
        record=record,
        operation="create",
        data_before=None,
        data_after=copy.deepcopy(values),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.create",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(records_service._filter_visible(values, allowed_read)),
            **audit.record_diff({}, records_service._filter_visible(values, allowed_read)),
        },
    )
    return record


async def _update_record_no_commit(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_id: int,
    payload: dict[str, Any],
    principal: Principal,
) -> Record:
    record = await records_service.get_record(session, collection, record_id)
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.update",
        write=True,
    )
    before = copy.deepcopy(dict(record.data or {}))
    allowed_write = await access.allowed_fields(session, principal, collection, write=True)
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    records_service._ensure_write_fields(payload, collection, allowed_write)
    hidden_existing = (
        {key: value for key, value in before.items() if key not in allowed_write}
        if allowed_write is not None
        else {}
    )
    values = records_service.validate_payload(
        collection,
        ctx.registry,
        payload,
        partial=True,
        existing=dict(record.data or {}),
    )
    await relations.validate_references(session, collection, values)
    await records_service.ensure_unique_values(
        session,
        collection,
        values,
        exclude_record_id=record.id,
    )
    if hidden_existing:
        values.update(hidden_existing)
    record.data = values
    record.schema_version = collection.schema_version
    record.updated_at = utcnow()
    await records_service._ensure_record_row_access(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.update",
    )
    await record_versions.append_version(
        session,
        record=record,
        operation="update",
        data_before=before,
        data_after=copy.deepcopy(values),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.update",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(records_service._filter_visible(payload, allowed_read)),
            **audit.record_diff(
                records_service._filter_visible(before, allowed_read),
                records_service._filter_visible(values, allowed_read),
            ),
        },
    )
    await session.flush()
    return record


def _error_payload(exc: CrmError) -> dict[str, Any]:
    return {"code": exc.code, "message": exc.message, "details": exc.details}


async def bulk_create_records(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    records: list[dict[str, Any]],
    principal: Principal,
    *,
    mode: str = "atomic",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    _check_bulk_mode(mode)
    _check_bulk_limit(collection, len(records), ctx.settings.bulk_max_records)
    slug = collection.slug
    active_collection = collection

    async def action() -> tuple[dict[str, Any], str | None]:
        nonlocal active_collection
        results: list[dict[str, Any]] = []
        created_records: list[Record] = []
        if mode == "partial":
            for index, payload in enumerate(records):
                try:
                    record = await records_service.create_record(
                        session,
                        ctx,
                        active_collection,
                        payload,
                        principal,
                    )
                    response = (
                        await records_service.serialize_records(
                            session,
                            ctx,
                            active_collection,
                            [record],
                            principal=principal,
                        )
                    )[0]
                    results.append({"index": index, "ok": True, "record": response})
                except CrmError as exc:
                    await session.rollback()
                    active_collection = await collections_service.get_by_slug(session, slug)
                    results.append({"index": index, "ok": False, "error": _error_payload(exc)})
        else:
            try:
                for payload in records:
                    created_records.append(
                        await _insert_record_no_commit(
                            session,
                            ctx,
                            active_collection,
                            payload,
                            principal,
                        ),
                    )
                responses = await records_service.serialize_records(
                    session,
                    ctx,
                    active_collection,
                    created_records,
                    principal=principal,
                )
                await session.commit()
            except CrmError as exc:
                await session.rollback()
                await audit.record_failure(
                    ctx,
                    actor=principal.actor,
                    operation="record.create",
                    target=f"collection:{slug}",
                    reason=exc.message,
                    details={"code": exc.code, "details": exc.details, "mode": "atomic"},
                )
                raise
            except Exception:
                await session.rollback()
                raise
            results = [
                {"index": index, "ok": True, "record": response}
                for index, response in enumerate(responses)
            ]
        succeeded = sum(1 for item in results if item.get("ok"))
        response = {
            "slug": slug,
            "mode": mode,
            "total": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "results": results,
        }
        return response, None

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.bulk_create:{slug}",
        idempotency_key=idempotency_key,
        payload={"collection": slug, "mode": mode, "records": records},
        resource_type="record_bulk",
        operation="record.create",
        target=f"collection:{slug}",
        action=action,
    )


def _update_item(item: Any, index: int, slug: str) -> tuple[int, dict[str, Any]]:
    if not isinstance(item, dict):
        raise ValidationError(
            "Элемент bulk-обновления должен быть объектом",
            details={"index": index, "collection": slug},
        )
    raw_id = item.get("id", item.get("record_id"))
    if not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise ValidationError(
            "Не указан идентификатор записи",
            details={"index": index, "collection": slug},
        )
    raw_data = item.get("data")
    if isinstance(raw_data, dict):
        return raw_id, raw_data
    data = {
        key: value
        for key, value in item.items()
        if key not in {"id", "record_id"}
    }
    return raw_id, data


async def bulk_update_records(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    items: list[Any],
    principal: Principal,
    *,
    mode: str = "atomic",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    _check_bulk_mode(mode)
    _check_bulk_limit(collection, len(items), ctx.settings.bulk_max_records)
    slug = collection.slug
    parsed = [_update_item(item, index, slug) for index, item in enumerate(items)]
    active_collection = collection

    async def action() -> tuple[dict[str, Any], str | None]:
        nonlocal active_collection
        results: list[dict[str, Any]] = []
        if mode == "partial":
            for index, (record_id, payload) in enumerate(parsed):
                try:
                    response = await update_record(
                        session,
                        ctx,
                        active_collection,
                        record_id,
                        payload,
                        principal,
                    )
                    results.append({"index": index, "ok": True, "record": response})
                except CrmError as exc:
                    await session.rollback()
                    active_collection = await collections_service.get_by_slug(session, slug)
                    results.append({"index": index, "ok": False, "error": _error_payload(exc)})
        else:
            try:
                updated_records = [
                    await _update_record_no_commit(
                        session,
                        ctx,
                        active_collection,
                        record_id,
                        payload,
                        principal,
                    )
                    for record_id, payload in parsed
                ]
                responses = await records_service.serialize_records(
                    session,
                    ctx,
                    active_collection,
                    updated_records,
                    principal=principal,
                )
                await session.commit()
            except CrmError as exc:
                await session.rollback()
                await audit.record_failure(
                    ctx,
                    actor=principal.actor,
                    operation="record.update",
                    target=f"collection:{slug}",
                    reason=exc.message,
                    details={"code": exc.code, "details": exc.details, "mode": "atomic"},
                )
                raise
            except Exception:
                await session.rollback()
                raise
            results = [
                {"index": index, "ok": True, "record": response}
                for index, response in enumerate(responses)
            ]
        succeeded = sum(1 for item in results if item.get("ok"))
        response = {
            "slug": slug,
            "mode": mode,
            "total": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "results": results,
        }
        return response, None

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.bulk_update:{slug}",
        idempotency_key=idempotency_key,
        payload={"collection": slug, "mode": mode, "items": items},
        resource_type="record_bulk",
        operation="record.update",
        target=f"collection:{slug}",
        action=action,
    )


def _delete_id(item: Any, index: int, slug: str) -> int:
    if isinstance(item, dict):
        item = item.get("id", item.get("record_id"))
    if not isinstance(item, int) or isinstance(item, bool):
        raise ValidationError(
            "Элемент bulk-удаления должен быть идентификатором записи",
            details={"index": index, "collection": slug},
        )
    return item


async def bulk_delete_records(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_ids: list[Any],
    principal: Principal,
    *,
    mode: str = "atomic",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    _check_bulk_mode(mode)
    _check_bulk_limit(collection, len(record_ids), ctx.settings.bulk_max_records)
    slug = collection.slug
    parsed = [_delete_id(item, index, slug) for index, item in enumerate(record_ids)]
    active_collection = collection

    async def action() -> tuple[dict[str, Any], str | None]:
        nonlocal active_collection
        if mode == "atomic":
            try:
                for record_id in parsed:
                    record = await records_service.get_record(
                        session,
                        active_collection,
                        record_id,
                    )
                    await access.ensure_record_allowed(
                        session,
                        ctx,
                        principal,
                        active_collection,
                        record,
                        operation="record.delete",
                        write=True,
                    )
                    await relations.plan_deletion(session, active_collection, record)
            except CrmError:
                await session.rollback()
                raise
        results: list[dict[str, Any]] = []
        for index, record_id in enumerate(parsed):
            try:
                record = await records_service.get_record(session, active_collection, record_id)
                await access.ensure_record_allowed(
                    session,
                    ctx,
                    principal,
                    active_collection,
                    record,
                    operation="record.delete",
                    write=True,
                )
                await records_service.delete_record(session, active_collection, record, principal)
                results.append(
                    {"index": index, "ok": True, "record_id": record_id},
                )
            except CrmError as exc:
                await session.rollback()
                if mode == "atomic":
                    raise
                active_collection = await collections_service.get_by_slug(session, slug)
                results.append({"index": index, "ok": False, "error": _error_payload(exc)})
        succeeded = sum(1 for item in results if item.get("ok"))
        response = {
            "slug": slug,
            "mode": mode,
            "total": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "results": results,
        }
        return response, None

    return await _with_idempotency(
        session,
        ctx,
        principal,
        scope=f"records.bulk_delete:{slug}",
        idempotency_key=idempotency_key,
        payload={"collection": slug, "mode": mode, "record_ids": record_ids},
        resource_type="record_bulk",
        operation="record.delete",
        target=f"collection:{slug}",
        action=action,
    )
