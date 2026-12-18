from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import access
from ..services import drafts as drafts_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import (
    DraftApplyPayload,
    DraftPatchPayload,
    DraftPayload,
    DraftRejectPayload,
)

router = APIRouter(tags=["drafts"], prefix="/api/drafts")


@router.post("", status_code=201)
async def create_draft(
    payload: DraftPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.create")
    draft = await drafts_service.create_draft(
        session,
        ctx,
        principal,
        operations=payload.operations,
        raw=payload.raw,
        base_version=payload.base_version,
        idempotency_key=payload.idempotency_key,
        note=payload.note,
        auto=payload.auto,
    )
    return drafts_service.serialize_draft(draft)


@router.get("")
async def list_drafts(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.list")
    rows = await drafts_service.list_drafts(session, status=status, limit=limit, offset=offset)
    return {
        "items": [drafts_service.serialize_draft(row) for row in rows],
        "total": await drafts_service.count_drafts(session, status=status),
    }


@router.get("/{draft_id}")
async def get_draft(
    draft_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.read", target=f"draft:{draft_id}")
    draft = await drafts_service.get_draft(session, draft_id)
    return drafts_service.serialize_draft(draft)


@router.get("/{draft_id}/preview")
async def preview_draft(
    draft_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.preview", target=f"draft:{draft_id}")
    draft, preview = await drafts_service.preview_draft(session, ctx, draft_id)
    return {"draft": drafts_service.serialize_draft(draft), "preview": preview}


@router.patch("/{draft_id}")
async def patch_draft(
    draft_id: int,
    payload: DraftPatchPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.update", target=f"draft:{draft_id}")
    draft = await drafts_service.patch_draft(
        session,
        ctx,
        principal,
        draft_id,
        operations=payload.operations,
        raw=payload.raw,
        note=payload.note,
    )
    return drafts_service.serialize_draft(draft)


@router.post("/{draft_id}/apply")
async def apply_draft(
    draft_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: DraftApplyPayload | None = None,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.apply", target=f"draft:{draft_id}")
    confirm = payload.confirm_destructive if payload is not None else False
    draft, result = await drafts_service.apply_draft(
        session,
        ctx,
        principal,
        draft_id,
        confirm_destructive=confirm,
    )
    return {"draft": drafts_service.serialize_draft(draft), "result": result}


@router.post("/{draft_id}/reject")
async def reject_draft(
    draft_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: DraftRejectPayload | None = None,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="draft.reject", target=f"draft:{draft_id}")
    draft = await drafts_service.reject_draft(
        session,
        ctx,
        principal,
        draft_id,
        reason=payload.reason if payload is not None else None,
    )
    return drafts_service.serialize_draft(draft)
