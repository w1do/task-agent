"""Tools for the audit journal, runtime settings, schema versions and rollback."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..core_client import CoreClient
from .common import compact, describe_draft


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def get_audit_log(
        actor_type: Annotated[str | None, Field(description="agent или user")] = None,
        actor_id: str | None = None,
        operation: str | None = None,
        result: Annotated[str | None, Field(description="success или failure")] = None,
        target: str | None = None,
        since: Annotated[str | None, Field(description="ISO-дата/время начала выборки")] = None,
        until: Annotated[str | None, Field(description="ISO-дата/время конца выборки")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        """Неизменяемый журнал аудита: актор, операция, цель, результат, причина отказа."""
        params = compact(
            actor_type=actor_type,
            actor_id=actor_id,
            operation=operation,
            result=result,
            target=target,
            since=since,
            until=until,
        )
        params.update({"limit": limit, "offset": offset})
        return await client.request("GET", "/api/audit", params=params)

    @mcp.tool()
    async def get_settings() -> dict[str, Any]:
        """Текущие настройки ядра: авторежим и версии."""
        return await client.request("GET", "/api/settings")

    @mcp.tool()
    async def set_auto_mode(enabled: bool) -> dict[str, Any]:
        """Включить или выключить авторежим применения аддитивных черновиков."""
        return await client.request("PUT", "/api/settings", json={"auto_mode": enabled})

    @mcp.tool()
    async def list_versions(slug: str) -> dict[str, Any]:
        """Версии схемы коллекции снимками — для истории и отката."""
        return await client.request("GET", f"/api/collections/{slug}/versions")

    @mcp.tool()
    async def rollback_collection(
        slug: str,
        version: Annotated[int, Field(ge=1, description="Версия схемы, к которой откатываемся")],
    ) -> dict[str, Any]:
        """Создать черновик отката коллекции к выбранной версии; применяется через apply_draft."""
        payload = await client.request(
            "POST",
            f"/api/collections/{slug}/rollback",
            json={"version": version},
        )
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(client, draft, preview=payload.get("preview"))
