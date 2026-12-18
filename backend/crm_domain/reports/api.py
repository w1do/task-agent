from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.reports import service as reports_service

router = APIRouter(tags=["crm-reports"], prefix="/api/crm/reports")


@router.get("/funnel")
async def funnel_report(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> dict[str, Any]:
    return await reports_service.funnel_report(
        session,
        ctx,
        principal,
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/conversion")
async def conversion_report(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    bucket: str = "month",
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> dict[str, Any]:
    return await reports_service.conversion_report(
        session,
        ctx,
        principal,
        bucket=bucket,
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/revenue")
async def revenue_report(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    bucket: str = "month",
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> dict[str, Any]:
    return await reports_service.revenue_report(
        session,
        ctx,
        principal,
        bucket=bucket,
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/managers")
async def managers_report(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    pipeline_id: int | None = None,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> dict[str, Any]:
    return await reports_service.managers_report(
        session,
        ctx,
        principal,
        pipeline_id=pipeline_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/overdue-tasks")
async def overdue_tasks_report(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    assignee: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    return await reports_service.overdue_tasks_report(
        session,
        ctx,
        principal,
        assignee=assignee,
        limit=limit,
    )
