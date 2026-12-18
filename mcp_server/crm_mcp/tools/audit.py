from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService
from .common import describe_draft


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Неизменяемый журнал аудита: актор, операция, цель, результат, причина отказа.""",
    )
    async def get_audit_log(
        actor_type: Annotated[str | None, Field(description="agent или user")] = None,
        actor_id: str | None = None,
        operation: str | None = None,
        result: Annotated[str | None, Field(description="success или failure")] = None,
        target: str | None = None,
        since: Annotated[str | None, Field(description="ISO-дата/время начала выборки")] = None,
        until: Annotated[str | None, Field(description="ISO-дата/время конца выборки")] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.get_audit_log(
            actor_type=actor_type,
            actor_id=actor_id,
            operation=operation,
            result=result,
            target=target,
            since=since,
            until=until,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(
        description="""Текущие настройки ядра: авторежим и версии.""",
    )
    async def get_settings() -> dict[str, Any]:
        return await service.get_settings()

    @mcp.tool(
        description="""Включить или выключить авторежим применения аддитивных черновиков.""",
    )
    async def set_auto_mode(enabled: bool) -> dict[str, Any]:
        return await service.set_auto_mode(enabled)

    @mcp.tool(
        description="""Версии схемы коллекции снимками — для истории и отката.""",
    )
    async def list_versions(
        slug: str,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_versions(slug, cursor=cursor, limit=limit)

    @mcp.tool(
        description=(
            'Создать черновик отката коллекции к выбранной версии; применяется через apply_draft. '
            'При применении схема восстанавливается из версии, а значения полей — из снапшота '
            'данных этой версии; если снапшота нет, превью предупреждает, что данные не восстановятся.'
        ),
    )
    async def rollback_collection(
        slug: str,
        version: Annotated[int, Field(ge=1, description="Версия схемы, к которой откатываемся")],
    ) -> dict[str, Any]:
        payload = await service.rollback_collection(slug, version)
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(service, draft, preview=payload.get("preview"))
