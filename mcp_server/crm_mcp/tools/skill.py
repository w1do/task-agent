"""Skill package compatibility tool."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..core_client import CoreClient
from ..errors import raise_tool_error
from ..skill.compat import SKILL_VERSION_MISMATCH, evaluate


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def check_skill_compatibility(skill_version: str, core_version: str) -> dict[str, Any]:
        """Проверить совместимость skill-пакета с этим сервером MCP и его ядром.

        Аргументы — значения skill_version и core_version из manifest.json пакета.
        Совместимо, если совпадает major (при major 0 — ещё и minor): skill_version против версии
        сервера, core_version против версии ядра; ядро должно попадать в поддерживаемый диапазон.
        При несовместимости — ошибка SKILL_VERSION_MISMATCH с деталями {skill, server, core},
        при недоступном ядре — CORE_UNAVAILABLE.
        """
        live_core = await client.core_version()
        report = evaluate(skill_version, core_version, live_core_version=live_core)
        if not report.compatible:
            raise_tool_error(SKILL_VERSION_MISMATCH, report.message(), report.details)
        return {
            **report.to_dict(),
            "message": "Skill-пакет совместим с сервером MCP и его ядром.",
        }
