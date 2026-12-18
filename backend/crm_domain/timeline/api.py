from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.timeline import service as timeline_service

router = APIRouter(tags=["crm-timeline"], prefix="/api/crm")


@router.get("/timeline/{entity_type}/{entity_id}")
async def get_timeline(
    entity_type: str,
    entity_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await timeline_service.list_timeline(
        session,
        ctx,
        principal,
        entity_type,
        entity_id,
        cursor=cursor,
        limit=limit,
    )


@router.post("/timeline/{entity_type}/{entity_id}/activities", status_code=201)
async def add_activity(
    entity_type: str,
    entity_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await timeline_service.add_activity(
        session,
        ctx,
        principal,
        entity_type,
        entity_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/timeline/{entity_type}/{entity_id}/comments")
async def list_comments(
    entity_type: str,
    entity_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await timeline_service.list_comments(
        session,
        ctx,
        principal,
        entity_type,
        entity_id,
        cursor=cursor,
        limit=limit,
    )


@router.post("/timeline/{entity_type}/{entity_id}/comments", status_code=201)
async def add_comment(
    entity_type: str,
    entity_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await timeline_service.add_comment(
        session,
        ctx,
        principal,
        entity_type,
        entity_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/notifications")
async def list_notifications(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    recipient: str | None = None,
    unread: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await timeline_service.list_notifications(
        session,
        ctx,
        principal,
        recipient=recipient,
        unread_only=unread,
        cursor=cursor,
        limit=limit,
    )


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await timeline_service.mark_notification_read(
        session,
        ctx,
        principal,
        notification_id,
        idempotency_key=idempotency_key,
    )
