"""Record CRUD with filters, search, sorting and pagination."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Query

from ..services import access
from ..services import collections as collections_service
from ..services import records as records_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["records"])


@router.get("/api/collections/{slug}/records")
def list_records(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    filters: Annotated[list[str] | None, Query(alias="filter")] = None,
    q: str | None = None,
    sort: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_read(session, ctx, principal, collection, operation="record.list")
    rows, total = records_service.list_records(
        session,
        ctx.registry,
        collection,
        filters=filters,
        query=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [records_service.serialize_record(row, collection, ctx.registry) for row in rows],
        "total": total,
        "limit": min(limit, records_service.MAX_LIMIT),
        "offset": max(offset, 0),
    }


@router.post("/api/collections/{slug}/records", status_code=201)
def create_record(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_write(session, ctx, principal, collection, operation="record.create")
    record = records_service.create_record(session, ctx, collection, payload, principal)
    return records_service.serialize_record(record, collection, ctx.registry)


@router.get("/api/collections/{slug}/records/{record_id}")
def get_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_read(session, ctx, principal, collection, operation="record.read")
    record = records_service.get_record(session, collection, record_id)
    return records_service.serialize_record(record, collection, ctx.registry)


@router.patch("/api/collections/{slug}/records/{record_id}")
def update_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_write(session, ctx, principal, collection, operation="record.update")
    record = records_service.get_record(session, collection, record_id)
    record = records_service.update_record(
        session,
        ctx,
        collection,
        record,
        payload,
        principal,
        partial=True,
    )
    return records_service.serialize_record(record, collection, ctx.registry)


@router.put("/api/collections/{slug}/records/{record_id}")
def replace_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_write(session, ctx, principal, collection, operation="record.update")
    record = records_service.get_record(session, collection, record_id)
    record = records_service.update_record(
        session,
        ctx,
        collection,
        record,
        payload,
        principal,
        partial=False,
    )
    return records_service.serialize_record(record, collection, ctx.registry)


@router.delete("/api/collections/{slug}/records/{record_id}", status_code=204)
def delete_record(
    slug: str,
    record_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> None:
    collection = collections_service.get_by_slug(session, slug)
    access.require_write(session, ctx, principal, collection, operation="record.delete")
    record = records_service.get_record(session, collection, record_id)
    records_service.delete_record(session, collection, record, principal)
    return None
