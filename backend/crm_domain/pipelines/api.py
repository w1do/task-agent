from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.pipelines import service as pipelines_service

router = APIRouter(tags=["crm-pipelines"], prefix="/api/crm")


@router.get("/pipelines")
async def list_pipelines(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await pipelines_service.list_pipelines(
        session,
        ctx,
        principal,
        cursor=cursor,
        limit=limit,
        trash=trash,
    )


@router.post("/pipelines", status_code=201)
async def create_pipeline(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await pipelines_service.create_pipeline(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/pipelines/{pipeline_id}")
async def get_pipeline(
    pipeline_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    del ctx, principal
    pipeline = await pipelines_service.get_pipeline(session, pipeline_id)
    return pipelines_service.serialize_pipeline(pipeline)


@router.patch("/pipelines/{pipeline_id}")
async def update_pipeline(
    pipeline_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await pipelines_service.update_pipeline(
        session,
        ctx,
        principal,
        pipeline_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/pipelines/{pipeline_id}", status_code=204)
async def delete_pipeline(
    pipeline_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await pipelines_service.delete_pipeline(
        session,
        ctx,
        principal,
        pipeline_id,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/pipelines/{pipeline_id}/stages", status_code=201)
async def create_stage(
    pipeline_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await pipelines_service.create_stage(
        session,
        ctx,
        principal,
        pipeline_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.patch("/pipelines/{pipeline_id}/stages/{stage_id}")
async def update_stage(
    pipeline_id: int,
    stage_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    del pipeline_id
    return await pipelines_service.update_stage(
        session,
        ctx,
        principal,
        stage_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/pipelines/{pipeline_id}/stages/{stage_id}", status_code=204)
async def delete_stage(
    pipeline_id: int,
    stage_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    del pipeline_id
    await pipelines_service.delete_stage(
        session,
        ctx,
        principal,
        stage_id,
        idempotency_key=idempotency_key,
    )
    return None
