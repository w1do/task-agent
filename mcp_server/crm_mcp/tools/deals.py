from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Сделки с поиском, фильтрами и курсорной пагинацией.")
    async def list_deals(
        q: Annotated[str | None, Field(description="Поиск по названию и описанию")] = None,
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        stage_id: Annotated[int | None, Field(description="Стадия")] = None,
        contact_id: Annotated[int | None, Field(description="Контакт")] = None,
        company_id: Annotated[int | None, Field(description="Компания")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        status: Annotated[str | None, Field(description="Статус: open, won, lost")] = None,
        tag: Annotated[str | None, Field(description="Тег")] = None,
        trash: Annotated[bool, Field(description="Показать удалённые сделки")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_deals(
            q=q,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            contact_id=contact_id,
            company_id=company_id,
            owner=owner,
            status=status,
            tag=tag,
            trash=trash,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Сделка по идентификатору.")
    async def get_deal(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
    ) -> dict[str, Any]:
        return await service.get_deal(deal_id)

    @mcp.tool(description="Создать сделку; сумма в минорных единицах и валюта.")
    async def create_deal(
        data: Annotated[dict[str, Any], Field(description="Поля сделки")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_deal(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Частично обновить сделку.")
    async def update_deal(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля сделки")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_deal(deal_id, data, idempotency_key=idempotency_key)

    @mcp.tool(description="Мягко удалить сделку; требуется confirm=true.")
    async def delete_deal(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления сделки требуется confirm=true",
                {"deal_id": deal_id},
            )
        return await service.delete_deal(deal_id)

    @mcp.tool(description="Восстановить сделку из корзины.")
    async def restore_deal(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
    ) -> dict[str, Any]:
        return await service.restore_deal(deal_id)

    @mcp.tool(description="Перевести сделку на другую стадию по правилам воронки.")
    async def change_deal_stage(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
        stage_id: Annotated[int, Field(description="Целевая стадия")],
        lost_reason: Annotated[
            str | None,
            Field(description="Причина проигрыша для стадии типа lost"),
        ] = None,
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"stage_id": stage_id}
        if lost_reason is not None:
            payload["lost_reason"] = lost_reason
        return await service.change_deal_stage(
            deal_id,
            payload,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="История стадий сделки со временем в стадии.")
    async def deal_stage_history(
        deal_id: Annotated[int, Field(description="Идентификатор сделки")],
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.deal_stage_history(deal_id, cursor=cursor, limit=limit)

    @mcp.tool(description="Сводка сделок: количество и сумма по статусам.")
    async def aggregate_deals(
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        stage_id: Annotated[int | None, Field(description="Стадия")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        status: Annotated[str | None, Field(description="Статус сделки")] = None,
    ) -> dict[str, Any]:
        return await service.aggregate_deals(
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            owner=owner,
            status=status,
        )
