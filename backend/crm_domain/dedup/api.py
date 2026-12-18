from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.dedup import service as dedup_service

router = APIRouter(tags=["crm-dedup"], prefix="/api/crm")


@router.get("/duplicates")
async def find_duplicates(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: str = "contact",
    threshold: float = dedup_service.DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    return await dedup_service.find_duplicates(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        threshold=threshold,
    )


@router.post("/duplicates/merge")
async def merge_duplicates(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await dedup_service.merge_duplicates(
        session,
        ctx,
        principal,
        entity_type=str(payload.get("entity_type", "contact")),
        primary_id=int(payload["primary_id"]),
        duplicate_id=int(payload["duplicate_id"]),
        field_rules=payload.get("field_rules"),
        idempotency_key=idempotency_key,
    )


@router.get("/merges")
async def list_merges(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: str | None = None,
    entity_id: int | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await dedup_service.list_merges(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        entity_id=entity_id,
        cursor=cursor,
        limit=limit,
    )
