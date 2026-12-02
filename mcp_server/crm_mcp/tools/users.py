"""Tools for users and per-collection access rights."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..core_client import CoreClient
from ..errors import raise_tool_error


async def _resolve_user_id(
    client: CoreClient,
    *,
    user_id: int | None,
    email: str | None,
) -> int:
    """Accept either ``user_id`` or ``email``; resolve the e-mail through the core."""
    if user_id is not None:
        return user_id
    if not email:
        raise_tool_error(
            "VALIDATION_ERROR",
            "Укажите user_id или email пользователя",
            {"user_id": user_id, "email": email},
        )
    listing = await client.request("GET", "/api/users")
    needle = email.strip().lower()
    for item in listing.get("items", []):
        if str(item.get("email", "")).lower() == needle:
            return int(item["id"])
    raise_tool_error("NOT_FOUND", f"Пользователь «{email}» не найден", {"email": email})


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def list_users() -> dict[str, Any]:
        """Пользователи ЦРМ с их правами на разделы."""
        return await client.request("GET", "/api/users")

    @mcp.tool()
    async def create_user(
        email: str,
        password: str,
        display_name: str | None = None,
        is_superadmin: bool = False,
    ) -> dict[str, Any]:
        """Создать пользователя ЦРМ; по умолчанию без прав на разделы."""
        return await client.request(
            "POST",
            "/api/users",
            json={
                "email": email,
                "password": password,
                "display_name": display_name,
                "is_superadmin": is_superadmin,
            },
        )

    @mcp.tool()
    async def grant_access(
        collection: str,
        user_id: int | None = None,
        email: str | None = None,
        can_read: bool = True,
        can_write: bool = True,
    ) -> dict[str, Any]:
        """Выдать пользователю доступ к разделу: чтение и/или запись."""
        resolved = await _resolve_user_id(client, user_id=user_id, email=email)
        return await client.request(
            "PUT",
            f"/api/users/{resolved}/permissions",
            json={"collection": collection, "can_read": can_read, "can_write": can_write},
        )

    @mcp.tool()
    async def revoke_access(
        collection: str,
        user_id: int | None = None,
        email: str | None = None,
    ) -> dict[str, Any]:
        """Отозвать у пользователя доступ к разделу."""
        resolved = await _resolve_user_id(client, user_id=user_id, email=email)
        await client.request("DELETE", f"/api/users/{resolved}/permissions/{collection}")
        return {"revoked": True, "user_id": resolved, "collection": collection}
