from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Лента активностей сущности с курсорной пагинацией.")
    async def list_timeline(
        entity_type: Annotated[str, Field(description="Тип: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_timeline(
            entity_type,
            entity_id,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Добавить активность: звонок, письмо, встреча или заметка.")
    async def add_activity(
        entity_type: Annotated[str, Field(description="Тип: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        data: Annotated[dict[str, Any], Field(description="Поля активности")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.add_activity(
            entity_type,
            entity_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Комментарии сущности с упоминаниями.")
    async def list_comments(
        entity_type: Annotated[str, Field(description="Тип: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_comments(
            entity_type,
            entity_id,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Добавить комментарий; @упоминания создают уведомления.")
    async def add_comment(
        entity_type: Annotated[str, Field(description="Тип: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        data: Annotated[dict[str, Any], Field(description="Текст комментария и автор")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.add_comment(
            entity_type,
            entity_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Уведомления пользователя.")
    async def list_notifications(
        recipient: Annotated[
            str | None,
            Field(description="Получатель; * — все уведомления"),
        ] = None,
        unread: Annotated[bool, Field(description="Только непрочитанные")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_notifications(
            recipient=recipient,
            unread=unread,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Отметить уведомление прочитанным.")
    async def mark_notification_read(
        notification_id: Annotated[int, Field(description="Идентификатор уведомления")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.mark_notification_read(
            notification_id,
            idempotency_key=idempotency_key,
        )
