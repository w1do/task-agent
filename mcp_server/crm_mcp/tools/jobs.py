from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Статистика фоновой очереди, задачи и dead-letter.")
    async def list_jobs(
        status: Annotated[
            str | None,
            Field(description="Статус: queued, running, succeeded, failed, dead"),
        ] = None,
        kind: Annotated[str | None, Field(description="Вид задачи")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_jobs(
            status=status,
            kind=kind,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Повторить задачу из dead-letter.")
    async def retry_job(
        job_id: Annotated[int, Field(description="Идентификатор задачи")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.retry_job(job_id, idempotency_key=idempotency_key)
