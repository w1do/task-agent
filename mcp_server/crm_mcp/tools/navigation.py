"""Tools for views, menu, navigation and breadcrumbs."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..core_client import CoreClient
from ..errors import raise_tool_error
from .common import compact, create_draft_flow


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def set_view(
        slug: str,
        view: dict[str, Any],
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Заменить описание представления коллекции (например, {"kind": "table"})."""
        return await create_draft_flow(
            client,
            operations=[{"op": "set_view", "slug": slug, "view": view}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def get_navigation() -> dict[str, Any]:
        """Меню, разделы и хлебные крошки, собранные ядром из метаданных."""
        return await client.request("GET", "/api/navigation")

    @mcp.tool()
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
        """Создать или обновить пункт левого меню и привязать его к коллекции (черновик + превью)."""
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
            client,
            operations=[operation],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def delete_menu_item(
        label: str | None = None,
        menu_item_id: int | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Удалить пункт меню (вместе с дочерними) по подписи или идентификатору."""
        if label is None and menu_item_id is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Укажите label или menu_item_id пункта меню",
                {"label": label, "menu_item_id": menu_item_id},
            )
        operation = compact(op="delete_menu_item", label=label, id=menu_item_id)
        return await create_draft_flow(
            client,
            operations=[operation],
            idempotency_key=idempotency_key,
            note=note,
        )
