from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.webhooks import service as webhooks_service

router = APIRouter(tags=["crm-webhooks"], prefix="/api/crm")


@router.get("/webhooks")
async def list_webhooks(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await webhooks_service.list_subscriptions(
        session,
        ctx,
        principal,
        cursor=cursor,
        limit=limit,
    )


@router.post("/webhooks", status_code=201)
async def create_webhook(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await webhooks_service.create_subscription(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/webhooks/{webhook_id}")
async def get_webhook(
    webhook_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await webhooks_service.get_subscription_payload(
        session,
        ctx,
        principal,
        webhook_id,
    )


@router.patch("/webhooks/{webhook_id}")
async def update_webhook(
    webhook_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await webhooks_service.update_subscription(
        session,
        ctx,
        principal,
        webhook_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(
    webhook_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await webhooks_service.delete_subscription(
        session,
        ctx,
        principal,
        webhook_id,
    )


@router.get("/webhooks/{webhook_id}/deliveries")
async def list_webhook_deliveries(
    webhook_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    event_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await webhooks_service.list_deliveries(
        session,
        ctx,
        principal,
        subscription_id=webhook_id,
        event_id=event_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@router.get("/webhook-deliveries")
async def list_deliveries(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    subscription_id: int | None = None,
    event_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await webhooks_service.list_deliveries(
        session,
        ctx,
        principal,
        subscription_id=subscription_id,
        event_id=event_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@router.post("/webhook-deliveries/{delivery_id}/retry")
async def retry_delivery(
    delivery_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await webhooks_service.retry_delivery(
        session,
        ctx,
        principal,
        delivery_id,
        idempotency_key=idempotency_key,
    )
