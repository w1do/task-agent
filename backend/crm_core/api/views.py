from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import collections as collections_service
from ..services import views as views_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import ViewCreatePayload, ViewDefaultPayload, ViewUpdatePayload

router = APIRouter(tags=["views"])
MAX_VIEWS_LIMIT = 200


@router.get("/api/collections/{slug}/views")
async def list_views(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    rows = await views_service.list_views(session, ctx, collection, principal)
    start = max(offset, 0)
    if limit is not None:
        bounded = min(max(limit, 1), MAX_VIEWS_LIMIT)
        page = rows[start : start + bounded]
    else:
        bounded = 0
        page = rows[start:]
    return {
        "items": [views_service.serialize_view(row, collection) for row in page],
        "total": len(rows),
        "limit": bounded if limit is not None else len(rows),
        "offset": start,
    }


@router.post("/api/collections/{slug}/views", status_code=201)
async def create_view(
    slug: str,
    payload: ViewCreatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.create_view(
        session,
        ctx,
        collection,
        principal,
        name=payload.name,
        kind=payload.kind,
        config=payload.config,
        shared=payload.shared,
        is_default=payload.is_default,
    )
    return views_service.serialize_view(view, collection)


@router.put("/api/collections/{slug}/views/default")
async def set_default_view_from_payload(
    slug: str,
    payload: ViewDefaultPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.set_default_view(
        session,
        ctx,
        collection,
        principal,
        payload.view_id,
    )
    return views_service.serialize_view(view, collection)


@router.get("/api/collections/{slug}/views/{view_id}")
async def get_view(
    slug: str,
    view_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.get_view(
        session,
        ctx,
        collection,
        principal,
        view_id,
    )
    return views_service.serialize_view(view, collection)


@router.patch("/api/collections/{slug}/views/{view_id}")
@router.put("/api/collections/{slug}/views/{view_id}")
async def update_view(
    slug: str,
    view_id: int,
    payload: ViewUpdatePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.update_view(
        session,
        ctx,
        collection,
        principal,
        view_id,
        name=payload.name,
        kind=payload.kind,
        config=payload.config,
        shared=payload.shared,
        is_default=payload.is_default,
    )
    return views_service.serialize_view(view, collection)


@router.delete("/api/collections/{slug}/views/{view_id}")
async def delete_view(
    slug: str,
    view_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.delete_view(
        session,
        ctx,
        collection,
        principal,
        view_id,
    )
    return views_service.deleted_payload(view, collection)


@router.put("/api/collections/{slug}/views/{view_id}/default")
async def set_default_view(
    slug: str,
    view_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    collection = await collections_service.get_by_slug(session, slug)
    view = await views_service.set_default_view(
        session,
        ctx,
        collection,
        principal,
        view_id,
    )
    return views_service.serialize_view(view, collection)
