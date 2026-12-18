from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Фоновые миграции записей: статус, прогресс и ошибки задач.""",
    )
    async def list_migrations(
        status: Annotated[
            str | None,
            Field(description="Статус: pending, running, completed или failed"),
        ] = None,
        collection: Annotated[
            str | None,
            Field(description="Слаг коллекции"),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_migrations(
            status=status,
            collection=collection,
            cursor=cursor,
            limit=limit,
        )
