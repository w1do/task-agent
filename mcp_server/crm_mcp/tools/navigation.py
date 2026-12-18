from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..errors import raise_tool_error
from ..service.base import CrmService
from .common import compact, create_draft_flow


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Заменить описание представления коллекции (например, {"kind": "table"}).""",
    )
    async def set_view(
        slug: str,
        view: dict[str, Any],
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        return await create_draft_flow(
            service,
            operations=[{"op": "set_view", "slug": slug, "view": view}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Меню, разделы и хлебные крошки, собранные ядром из метаданных.""",
    )
    async def get_navigation() -> dict[str, Any]:
        return await service.get_navigation()

    @mcp.tool(
        description=(
            'Создать или обновить пункт левого меню и привязать его к коллекции (черновик + '
            'превью).'
        ),
    )
    async def upsert_menu_item(
        label: str,
        collection: str | None = None,
        icon: str | None = None,
        order: int | None = None,
        parent: str | None = None,
        menu_item_id: int | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        operation = compact(
            op="upsert_menu_item",
            label=label,
            collection=collection,
            icon=icon,
            order=order,
            parent=parent,
            id=menu_item_id,
        )
        return await create_draft_flow(
            service,
            operations=[operation],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Удалить пункт меню (вместе с дочерними) по подписи или идентификатору.""",
    )
    async def delete_menu_item(
        label: str | None = None,
        menu_item_id: int | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if label is None and menu_item_id is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Укажите label или menu_item_id пункта меню",
                {"label": label, "menu_item_id": menu_item_id},
            )
        operation = compact(op="delete_menu_item", label=label, id=menu_item_id)
        return await create_draft_flow(
            service,
            operations=[operation],
            idempotency_key=idempotency_key,
            note=note,
        )
