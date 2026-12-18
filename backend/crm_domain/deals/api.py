from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.deals import service as deals_service

router = APIRouter(tags=["crm-deals"], prefix="/api/crm")


@router.get("/deals")
async def list_deals(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    q: str | None = None,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    contact_id: int | None = None,
    company_id: int | None = None,
    owner: str | None = None,
    status: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await deals_service.list_deals(
        session,
        ctx,
        principal,
        q=q,
        pipeline_id=pipeline_id,
        stage_id=stage_id,
        contact_id=contact_id,
        company_id=company_id,
        owner=owner,
        status=status,
        tag=tag,
        trash=trash,
        cursor=cursor,
        limit=limit,
    )


@router.post("/deals", status_code=201)
async def create_deal(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await deals_service.create_deal(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/deals/aggregate")
async def aggregate_deals(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    owner: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    return await deals_service.aggregate_deals(
        session,
        ctx,
        principal,
        pipeline_id=pipeline_id,
        stage_id=stage_id,
        owner=owner,
        status=status,
    )


@router.get("/deals/{deal_id}")
async def get_deal(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    del ctx, principal
    deal = await deals_service.get_deal(session, deal_id)
    return deals_service.serialize_deal(deal)


@router.patch("/deals/{deal_id}")
async def update_deal(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await deals_service.update_deal(
        session,
        ctx,
        principal,
        deal_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/deals/{deal_id}", status_code=204)
async def delete_deal(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await deals_service.delete_deal(
        session,
        ctx,
        principal,
        deal_id,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/deals/{deal_id}/restore")
async def restore_deal(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await deals_service.restore_deal(session, ctx, principal, deal_id)


@router.post("/deals/{deal_id}/stage")
async def change_deal_stage(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await deals_service.change_deal_stage(
        session,
        ctx,
        principal,
        deal_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/deals/{deal_id}/stage-history")
async def deal_stage_history(
    deal_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await deals_service.deal_stage_history(
        session,
        ctx,
        principal,
        deal_id,
        cursor=cursor,
        limit=limit,
    )
