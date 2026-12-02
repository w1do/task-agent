"""Tools for the field module registry."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..core_client import CoreClient


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def list_modules() -> dict[str, Any]:
        """Реестр модулей полей: активные типы полей, версии, конфигурация и отклонённые модули."""
        return await client.request("GET", "/api/modules")

    @mcp.tool()
    async def rescan_modules() -> dict[str, Any]:
        """Пересканировать каталог модулей полей и обновить реестр в ядре."""
        return await client.request("POST", "/api/modules/rescan")

    @mcp.tool()
    async def register_module(name: str) -> dict[str, Any]:
        """Зарегистрировать модуль поля по имени каталога и вернуть его статус."""
        return await client.request("POST", f"/api/modules/{name}/register")
