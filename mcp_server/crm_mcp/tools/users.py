from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


async def _resolve_user_id(
    service: CrmService,
    *,
    user_id: int | None,
    email: str | None,
) -> int:
    if user_id is not None:
        return user_id
    if not email:
        raise_tool_error(
            "VALIDATION_ERROR",
            "Укажите user_id или email пользователя",
            {"user_id": user_id, "email": email},
        )
    listing = await service.list_users(cursor=None, limit=200)
    needle = email.strip().lower()
    for item in listing.get("items", []):
        if str(item.get("email", "")).lower() == needle:
            return int(item["id"])
    raise_tool_error("NOT_FOUND", f"Пользователь «{email}» не найден", {"email": email})


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Пользователи ЦРМ с их правами на разделы.""",
    )
    async def list_users(
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_users(cursor=cursor, limit=limit)

    @mcp.tool(
        description="""Создать пользователя ЦРМ; по умолчанию без прав на разделы.""",
    )
    async def create_user(
        email: str,
        password: str,
        display_name: str | None = None,
        is_superadmin: bool = False,
    ) -> dict[str, Any]:
        return await service.create_user(
            email=email,
            password=password,
            display_name=display_name,
            is_superadmin=is_superadmin,
        )

    @mcp.tool(
        description="""Выдать пользователю доступ к разделу: чтение и/или запись.""",
    )
    async def grant_access(
        collection: str,
        user_id: int | None = None,
        email: str | None = None,
        can_read: bool = True,
        can_write: bool = True,
    ) -> dict[str, Any]:
        resolved = await _resolve_user_id(service, user_id=user_id, email=email)
        return await service.grant_access(
            collection=collection,
            user_id=resolved,
            can_read=can_read,
            can_write=can_write,
        )

    @mcp.tool(
        description="""Отозвать у пользователя доступ к разделу.""",
    )
    async def revoke_access(
        collection: str,
        user_id: int | None = None,
        email: str | None = None,
    ) -> dict[str, Any]:
        resolved = await _resolve_user_id(service, user_id=user_id, email=email)
        return await service.revoke_access(collection=collection, user_id=resolved)
