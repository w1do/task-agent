from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Подписки на вебхуки с курсорной пагинацией.")
    async def list_webhooks(
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_webhooks(cursor=cursor, limit=limit)

    @mcp.tool(description="Подписка на вебхук по идентификатору.")
    async def get_webhook(
        webhook_id: Annotated[int, Field(description="Идентификатор подписки")],
    ) -> dict[str, Any]:
        return await service.get_webhook(webhook_id)

    @mcp.tool(description="Создать подписку на вебхук; секрет показывается один раз.")
    async def create_webhook(
        data: Annotated[dict[str, Any], Field(description="Поля подписки: name, url, events")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_webhook(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Изменить подписку на вебхук.")
    async def update_webhook(
        webhook_id: Annotated[int, Field(description="Идентификатор подписки")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля подписки")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_webhook(webhook_id, data, idempotency_key=idempotency_key)

    @mcp.tool(description="Удалить подписку на вебхук; требуется confirm=true.")
    async def delete_webhook(
        webhook_id: Annotated[int, Field(description="Идентификатор подписки")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления вебхука требуется confirm=true",
                {"webhook_id": webhook_id},
            )
        return await service.delete_webhook(webhook_id)

    @mcp.tool(description="Журнал доставок вебхуков: статус, код, длительность, попытки.")
    async def list_webhook_deliveries(
        subscription_id: Annotated[int | None, Field(description="Подписка")] = None,
        event_id: Annotated[int | None, Field(description="Событие outbox")] = None,
        status: Annotated[str | None, Field(description="Статус доставки")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_webhook_deliveries(
            subscription_id=subscription_id,
            event_id=event_id,
            status=status,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Повторить неудачную доставку вебхука.")
    async def retry_webhook_delivery(
        delivery_id: Annotated[int, Field(description="Идентификатор доставки")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.retry_webhook_delivery(
            delivery_id,
            idempotency_key=idempotency_key,
        )
