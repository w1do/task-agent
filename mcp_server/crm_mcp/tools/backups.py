from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Список резервных копий базы данных, новые сверху.""",
    )
    async def backup_list(
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.backup_list(cursor=cursor, limit=limit)

    @mcp.tool(
        description="""Создать резервную копию базы данных и вернуть её метаданные.""",
    )
    async def backup_create() -> dict[str, Any]:
        return await service.backup_create()

    @mcp.tool(
        description=(
            'Проверить резервную копию восстановлением во временную базу и сверить таблицы и '
            'миграции.'
        ),
    )
    async def backup_verify(backup_id: str) -> dict[str, Any]:
        return await service.backup_verify(backup_id)

    @mcp.tool(
        description=(
            'Восстановить базу из резервной копии. Без confirm=true возвращает '
            'CONFIRMATION_REQUIRED.'
        ),
    )
    async def backup_restore(
        backup_id: str,
        confirm: Annotated[
            bool,
            Field(description="Подтверждение восстановления базы; обязательно true"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.backup_restore(
            backup_id,
            confirm=confirm,
        )
