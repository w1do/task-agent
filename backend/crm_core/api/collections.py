"""Collection schema, versions and rollback endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import access
from ..services import collections as collections_service
from ..services import drafts as drafts_service
from ..services import versions as versions_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import RollbackPayload

router = APIRouter(tags=["collections"])


@router.get("/api/collections")
def list_collections(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    collections = collections_service.list_collections(session, principal)
    return {
        "items": [
            collections_service.serialize_collection(collection, ctx.registry)
            for collection in collections
        ],
        "total": len(collections),
    }


@router.get("/api/collections/{slug}")
def get_collection(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_read(session, ctx, principal, collection, operation="collection.read")
    return collections_service.serialize_collection(collection, ctx.registry)


@router.get("/api/collections/{slug}/versions")
def list_collection_versions(
    slug: str,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    collection = collections_service.get_by_slug(session, slug)
    access.require_read(session, ctx, principal, collection, operation="collection.versions")
    rows = versions_service.list_versions(session, collection)
    return {
        "items": [versions_service.serialize_version(row) for row in rows],
        "total": len(rows),
        "current_version": collection.schema_version,
    }


@router.post("/api/collections/{slug}/rollback")
def rollback_collection(
    slug: str,
    payload: RollbackPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    access.require_superadmin(
        ctx,
        principal,
        operation="collection.rollback",
        target=f"collection:{slug}",
    )
    collection = collections_service.get_by_slug(session, slug)
    draft = drafts_service.create_rollback_draft(session, ctx, principal, collection, payload.version)
    preview = drafts_service.build_preview(session, ctx, draft).to_dict()
    return {"draft": drafts_service.serialize_draft(draft), "preview": preview}
