from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.tasks import service as tasks_service

router = APIRouter(tags=["crm-tasks"], prefix="/api/crm")


@router.get("/tasks")
async def list_tasks(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    view: str | None = None,
    assignee: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    contact_id: int | None = None,
    company_id: int | None = None,
    deal_id: int | None = None,
    q: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await tasks_service.list_tasks(
        session,
        ctx,
        principal,
        view=view,
        assignee=assignee,
        status=status,
        priority=priority,
        contact_id=contact_id,
        company_id=company_id,
        deal_id=deal_id,
        q=q,
        trash=trash,
        cursor=cursor,
        limit=limit,
    )


@router.post("/tasks", status_code=201)
async def create_task(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await tasks_service.create_task(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    del ctx, principal
    task = await tasks_service.get_task(session, task_id)
    return tasks_service.serialize_task(task)


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await tasks_service.update_task(
        session,
        ctx,
        principal,
        task_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await tasks_service.delete_task(
        session,
        ctx,
        principal,
        task_id,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/tasks/{task_id}/restore")
async def restore_task(
    task_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await tasks_service.restore_task(session, ctx, principal, task_id)


@router.get("/reminders")
async def list_reminders(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    task_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await tasks_service.list_reminders(
        session,
        ctx,
        principal,
        task_id=task_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@router.post("/reminders", status_code=201)
async def create_reminder(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await tasks_service.create_reminder(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/reminders/{reminder_id}", status_code=204)
async def delete_reminder(
    reminder_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await tasks_service.delete_reminder(
        session,
        ctx,
        principal,
        reminder_id,
        idempotency_key=idempotency_key,
    )
    return None
