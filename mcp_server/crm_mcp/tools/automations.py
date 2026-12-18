from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Правила автоматизаций «триггер → условие → действие».")
    async def list_automations(
        trigger_event: Annotated[str | None, Field(description="Событие-триггер")] = None,
        enabled: Annotated[bool | None, Field(description="Только включённые или выключенные")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_automations(
            trigger_event=trigger_event,
            enabled=enabled,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Правило автоматизации по идентификатору.")
    async def get_automation(
        automation_id: Annotated[int, Field(description="Идентификатор автоматизации")],
    ) -> dict[str, Any]:
        return await service.get_automation(automation_id)

    @mcp.tool(description="Создать правило автоматизации.")
    async def create_automation(
        data: Annotated[dict[str, Any], Field(description="Поля: name, trigger_event, conditions, actions")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_automation(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Изменить правило автоматизации.")
    async def update_automation(
        automation_id: Annotated[int, Field(description="Идентификатор автоматизации")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля автоматизации")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_automation(
            automation_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Удалить правило автоматизации; требуется confirm=true.")
    async def delete_automation(
        automation_id: Annotated[int, Field(description="Идентификатор автоматизации")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления автоматизации требуется confirm=true",
                {"automation_id": automation_id},
            )
        return await service.delete_automation(automation_id)

    @mcp.tool(description="Журнал запусков автоматизаций.")
    async def list_automation_runs(
        automation_id: Annotated[int | None, Field(description="Автоматизация")] = None,
        status: Annotated[str | None, Field(description="Статус запуска")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_automation_runs(
            automation_id=automation_id,
            status=status,
            cursor=cursor,
            limit=limit,
        )
