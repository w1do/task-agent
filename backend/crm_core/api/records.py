from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header, Query

from ..errors import ValidationError
from ..services import access, records_facade, search_facade
from ..services import aggregations as aggregations_service
from ..services import board as board_service
from ..services import collections as collections_service
from ..services import record_versions as record_versions_service
from ..services import records as records_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["records"])


def _include_values(
    include: list[str] | None,
    expand: list[str] | None,
) -> list[str] | None:
    values = [*(include or []), *(expand or [])]
    return values or None


def _bulk_list(payload: dict[str, Any], *keys: str) -> list[Any]:
    for key in keys:
        value = payload.get(key)
        if value is not None:
            if not isinstance(value, list):
                raise ValidationError(
                    f"Поле «{key}» должно быть списком",
                    details={"field": key},
                )
            return value
    raise ValidationError(
        "Не передан список записей",
        details={"fields": list(keys)},
    )


def _bulk_mode(payload: dict[str, Any]) -> str:
    mode = payload.get("mode", "atomic")
    return mode if isinstance(mode, str) else "atomic"


@router.get("/api/collections/{slug}/records")
async def list_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    filters: Annotated[list[str] | None, Query(alias="filter")] = None,
    q: str | None = None,
    sort: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    offset: int = 0,
    trash: bool = False,
    include: Annotated[list[str] | None, Query()] = None,
    expand: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_read(session, ctx, principal, collection, operation="record.list")
    rows, total, next_cursor = await records_service.list_records(
        session,
        ctx.registry,
        collection,
        filters=filters,
        query=q,
        sort=sort,
        cursor=cursor,
        limit=limit,
        offset=offset,
        trash=trash,
        ctx=ctx,
        principal=principal,
    )
    items = await records_service.serialize_records(
        session,
        ctx,
        collection,
        rows,
        include=_include_values(include, expand),
        principal=principal,
    )
    return {
        "items": items,
        "total": total,
        "limit": min(limit, records_service.MAX_LIMIT),
        "offset": max(offset, 0),
        "next_cursor": next_cursor,
    }


@router.post("/api/collections/{slug}/records", status_code=201)
async def create_record(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.create")
    return await records_facade.create_record(
        session,
        ctx,
        collection,
        payload,
        principal,
        idempotency_key=idempotency_key,
    )


@router.post("/api/collections/{slug}/records/bulk-create")
async def bulk_create_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.create")
    records = _bulk_list(payload, "records", "items")
    return await records_facade.bulk_create_records(
        session,
        ctx,
        collection,
        records,
        principal,
        mode=_bulk_mode(payload),
        idempotency_key=idempotency_key,
    )


@router.post("/api/collections/{slug}/records/bulk-update")
async def bulk_update_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.update")
    items = _bulk_list(payload, "items", "records")
    return await records_facade.bulk_update_records(
        session,
        ctx,
        collection,
        items,
        principal,
        mode=_bulk_mode(payload),
        idempotency_key=idempotency_key,
    )


@router.delete("/api/collections/{slug}/records/bulk-delete")
async def bulk_delete_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.delete")
    record_ids = _bulk_list(payload, "record_ids", "ids", "items")
    return await records_facade.bulk_delete_records(
        session,
        ctx,
        collection,
        record_ids,
        principal,
        mode=_bulk_mode(payload),
        idempotency_key=idempotency_key,
    )


@router.get("/api/search")
async def search_records(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    q: str,
    collections: Annotated[list[str] | None, Query()] = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await search_facade.search_records(
        session,
        ctx,
        principal,
        query=q,
        collections=collections,
        limit=limit,
        cursor=cursor,
    )


@router.get("/api/collections/{slug}/board")
async def board_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    group_by: str,
    filters: Annotated[list[str] | None, Query(alias="filter")] = None,
    q: str | None = None,
    sort: str | None = None,
    column: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    include: Annotated[list[str] | None, Query()] = None,
    expand: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    return await board_service.build_board(
        session,
        ctx,
        collection,
        principal,
        group_by=group_by,
        filters=filters,
        query=q,
        sort=sort,
        column=column,
        cursor=cursor,
        limit=limit,
        include=_include_values(include, expand),
    )


@router.get("/api/collections/{slug}/aggregate")
async def aggregate_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    metric: Annotated[list[str] | None, Query()] = None,
    metrics: Annotated[list[str] | None, Query()] = None,
    group_by: str | None = None,
    bucket: str | None = None,
    date_bucket: str | None = None,
    filters: Annotated[list[str] | None, Query(alias="filter")] = None,
    q: str | None = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_read(session, ctx, principal, collection, operation="record.aggregate")
    raw_metrics = [*(metric or []), *(metrics or [])]
    return await aggregations_service.aggregate_records(
        session,
        ctx.registry,
        collection,
        metrics=raw_metrics or None,
        group_by=group_by,
        bucket=bucket or date_bucket,
        filters=filters,
        query=q,
        ctx=ctx,
        principal=principal,
    )


@router.get("/api/collections/{slug}/records/{record_id}")
async def get_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    include: Annotated[list[str] | None, Query()] = None,
    expand: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_read(session, ctx, principal, collection, operation="record.read")
    record = await records_service.get_record(session, collection, record_id)
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.read",
    )
    return (await records_service.serialize_records(
        session,
        ctx,
        collection,
        [record],
        include=_include_values(include, expand),
        principal=principal,
    ))[0]


@router.patch("/api/collections/{slug}/records/{record_id}")
async def update_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.update")
    return await records_facade.update_record(
        session,
        ctx,
        collection,
        record_id,
        payload,
        principal,
        partial=True,
        idempotency_key=idempotency_key,
    )


@router.put("/api/collections/{slug}/records/{record_id}")
async def replace_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.update")
    return await records_facade.update_record(
        session,
        ctx,
        collection,
        record_id,
        payload,
        principal,
        partial=False,
        idempotency_key=idempotency_key,
    )


@router.delete("/api/collections/{slug}/records/{record_id}", status_code=204)
async def delete_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.delete")
    await records_facade.delete_record(
        session,
        ctx,
        collection,
        record_id,
        principal,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/api/collections/{slug}/records/{record_id}/restore")
async def restore_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.restore")
    record = await records_service.get_record(
        session,
        collection,
        record_id,
        include_deleted=True,
    )
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.restore",
        write=True,
    )
    record = await records_service.restore_record(session, ctx, collection, record_id, principal)
    return (
        await records_service.serialize_records(
            session,
            ctx,
            collection,
            [record],
            principal=principal,
        )
    )[0]


@router.delete(
    "/api/collections/{slug}/records/{record_id}/purge",
    status_code=204,
)
async def purge_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    confirm: bool = False,
) -> None:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_manage(session, ctx, principal, collection, operation="record.purge")
    record = await records_service.get_record(
        session,
        collection,
        record_id,
        include_deleted=True,
    )
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.purge",
        write=True,
    )
    await records_service.purge_record(
        session,
        collection,
        record_id,
        principal,
        confirm=confirm,
    )
    return None


@router.get("/api/collections/{slug}/records/{record_id}/versions")
async def list_record_versions(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_read(session, ctx, principal, collection, operation="record.versions")
    record, rows = await records_service.list_record_versions(session, collection, record_id)
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.versions",
    )
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    items = []
    for row in rows:
        item = record_versions_service.serialize_version(row)
        if allowed_read is not None:
            for key in ("before", "after"):
                value = item.get(key)
                if isinstance(value, dict):
                    item[key] = {
                        field_key: field_value
                        for field_key, field_value in value.items()
                        if field_key in allowed_read
                    }
        items.append(item)
    latest = items[0]["version"] if items else 0
    return {
        "record_id": record.id,
        "collection": collection.slug,
        "items": items,
        "total": len(items),
        "current_version": latest,
    }


@router.post("/api/collections/{slug}/records/{record_id}/versions/{version}/rollback")
async def rollback_record_version(
    slug: str,
    record_id: int,
    version: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    confirm: bool = False,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    await access.require_write(session, ctx, principal, collection, operation="record.rollback")
    record = await records_service.get_record(session, collection, record_id)
    await access.ensure_record_allowed(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.rollback",
        write=True,
    )
    record = await records_service.rollback_record_version(
        session,
        ctx,
        collection,
        record_id,
        version,
        principal,
        confirm=confirm,
    )
    return (
        await records_service.serialize_records(
            session,
            ctx,
            collection,
            [record],
            principal=principal,
        )
    )[0]
