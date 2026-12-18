from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.automations import service as automations_service
from crm_domain.timeline import service as timeline_service

router = APIRouter(tags=["crm-automations"], prefix="/api/crm")
notifications_router = APIRouter(tags=["crm-notifications"], prefix="/api")


@router.get("/automations")
async def list_automations(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    trigger_event: str | None = None,
    enabled: bool | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await automations_service.list_automations(
        session,
        ctx,
        principal,
        trigger_event=trigger_event,
        enabled=enabled,
        cursor=cursor,
        limit=limit,
    )


@router.post("/automations", status_code=201)
async def create_automation(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await automations_service.create_automation(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/automations/{automation_id}")
async def get_automation(
    automation_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await automations_service.get_automation_payload(
        session,
        ctx,
        principal,
        automation_id,
    )


@router.patch("/automations/{automation_id}")
async def update_automation(
    automation_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await automations_service.update_automation(
        session,
        ctx,
        principal,
        automation_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/automations/{automation_id}")
async def delete_automation(
    automation_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await automations_service.delete_automation(
        session,
        ctx,
        principal,
        automation_id,
    )


@router.get("/automations/{automation_id}/runs")
async def list_automation_runs(
    automation_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await automations_service.list_automation_runs(
        session,
        ctx,
        principal,
        automation_id=automation_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@router.get("/automation-runs")
async def list_all_automation_runs(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    automation_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await automations_service.list_automation_runs(
        session,
        ctx,
        principal,
        automation_id=automation_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@notifications_router.get("/notifications")
async def list_notifications(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    unread: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await timeline_service.list_notifications(
        session,
        ctx,
        principal,
        recipient=None,
        unread_only=unread,
        cursor=cursor,
        limit=limit,
    )


@notifications_router.post("/notifications/{notification_id}/read")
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


@notifications_router.post("/notifications/read-all")
async def mark_all_notifications_read(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await automations_service.mark_all_notifications_read(session, ctx, principal)
