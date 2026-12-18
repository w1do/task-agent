from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="Представления коллекции: свои и общие, с курсорной пагинацией.",
    )
    async def list_views(
        slug: Annotated[str, Field(description="Слаг коллекции")],
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_views(slug, cursor=cursor, limit=limit)

    @mcp.tool(description="Представление коллекции по идентификатору.")
    async def get_view(
        slug: Annotated[str, Field(description="Слаг коллекции")],
        view_id: Annotated[int, Field(ge=1, description="Идентификатор представления")],
    ) -> dict[str, Any]:
        return await service.get_view(slug, view_id)

    @mcp.tool(
        description=(
            "Создать представление коллекции: table, kanban, calendar или cards. "
            "Конфигурация проверяется по схеме коллекции и правам на поля."
        ),
    )
    async def create_view(
        slug: Annotated[str, Field(description="Слаг коллекции")],
        name: Annotated[str, Field(min_length=1, max_length=200, description="Название")],
        kind: Annotated[
            str,
            Field(description="Вид: table, kanban, calendar или cards"),
        ] = "table",
        config: Annotated[
            dict[str, Any] | None,
            Field(description="filters, sort, columns, group_by, date_field, card_fields"),
        ] = None,
        shared: Annotated[
            bool,
            Field(description="Общее представление; нужно право записи схемы"),
        ] = False,
        is_default: Annotated[bool, Field(description="Представление по умолчанию")] = False,
    ) -> dict[str, Any]:
        return await service.create_view(
            slug,
            name=name,
            kind=kind,
            config=config,
            shared=shared,
            is_default=is_default,
        )

    @mcp.tool(
        description=(
            "Изменить представление: название, вид, конфигурацию, общий доступ или "
            "признак представления по умолчанию."
        ),
    )
    async def update_view(
        slug: Annotated[str, Field(description="Слаг коллекции")],
        view_id: Annotated[int, Field(ge=1, description="Идентификатор представления")],
        name: Annotated[
            str | None,
            Field(min_length=1, max_length=200, description="Новое название"),
        ] = None,
        kind: Annotated[
            str | None,
            Field(description="Новый вид: table, kanban, calendar или cards"),
        ] = None,
        config: Annotated[
            dict[str, Any] | None,
            Field(
                description="Новая конфигурация: filters, sort, columns, group_by, date_field, card_fields",
            ),
        ] = None,
        shared: Annotated[
            bool | None,
            Field(description="Общий доступ; нужно право записи схемы"),
        ] = None,
        is_default: Annotated[
            bool | None,
            Field(description="Представление по умолчанию"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_view(
            slug,
            view_id,
            name=name,
            kind=kind,
            config=config,
            shared=shared,
            is_default=is_default,
        )

    @mcp.tool(description="Удалить представление коллекции.")
    async def delete_view(
        slug: Annotated[str, Field(description="Слаг коллекции")],
        view_id: Annotated[int, Field(ge=1, description="Идентификатор представления")],
    ) -> dict[str, Any]:
        return await service.delete_view(slug, view_id)
