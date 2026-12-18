from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Отчёт по воронке: стадии, конверсия, время в стадии.")
    async def report_funnel(
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        date_from: Annotated[str | None, Field(description="Дата начала ISO")] = None,
        date_to: Annotated[str | None, Field(description="Дата конца ISO")] = None,
    ) -> dict[str, Any]:
        return await service.report_funnel(
            pipeline_id=pipeline_id,
            owner=owner,
            date_from=date_from,
            date_to=date_to,
        )

    @mcp.tool(description="Конверсия сделок по периодам.")
    async def report_conversion(
        bucket: Annotated[str, Field(description="Интервал: day, week, month")] = "month",
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        date_from: Annotated[str | None, Field(description="Дата начала ISO")] = None,
        date_to: Annotated[str | None, Field(description="Дата конца ISO")] = None,
    ) -> dict[str, Any]:
        return await service.report_conversion(
            bucket=bucket,
            pipeline_id=pipeline_id,
            owner=owner,
            date_from=date_from,
            date_to=date_to,
        )

    @mcp.tool(description="Выручка по периодам и валютам в минорных единицах.")
    async def report_revenue(
        bucket: Annotated[str, Field(description="Интервал: day, week, month")] = "month",
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        date_from: Annotated[str | None, Field(description="Дата начала ISO")] = None,
        date_to: Annotated[str | None, Field(description="Дата конца ISO")] = None,
    ) -> dict[str, Any]:
        return await service.report_revenue(
            bucket=bucket,
            pipeline_id=pipeline_id,
            owner=owner,
            date_from=date_from,
            date_to=date_to,
        )

    @mcp.tool(description="Отчёт по менеджерам: сделки, победы и суммы по валютам.")
    async def report_managers(
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        date_from: Annotated[str | None, Field(description="Дата начала ISO")] = None,
        date_to: Annotated[str | None, Field(description="Дата конца ISO")] = None,
    ) -> dict[str, Any]:
        return await service.report_managers(
            pipeline_id=pipeline_id,
            date_from=date_from,
            date_to=date_to,
        )

    @mcp.tool(description="Просроченные открытые задачи.")
    async def report_overdue_tasks(
        assignee: Annotated[str | None, Field(description="Исполнитель")] = None,
        limit: Annotated[int, Field(ge=1, le=500)] = 200,
    ) -> dict[str, Any]:
        return await service.report_overdue_tasks(assignee=assignee, limit=limit)
