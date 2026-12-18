from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.task_queue import service as queue_service

router = APIRouter(tags=["jobs"], prefix="/api/jobs")


@router.get("")
async def list_jobs(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    status: str | None = None,
    kind: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    return await queue_service.overview(
        session,
        status=status,
        kind=kind,
        cursor=cursor,
        limit=limit,
    )


@router.post("/{job_id}/retry")
async def retry_job(
    job_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await queue_service.retry_job(
        session,
        ctx,
        principal,
        job_id,
        idempotency_key=idempotency_key,
    )
