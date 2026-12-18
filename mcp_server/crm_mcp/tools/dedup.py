from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Поиск дублей контактов или компаний по нормализованным ключам.")
    async def find_duplicates(
        entity_type: Annotated[str, Field(description="Тип сущности: contact или company")] = "contact",
        threshold: Annotated[float, Field(ge=0, le=1, description="Порог схожести имён")] = 0.85,
    ) -> dict[str, Any]:
        return await service.find_duplicates(entity_type=entity_type, threshold=threshold)

    @mcp.tool(description="Слить дубль с переносом связей; требуется confirm=true.")
    async def merge_duplicates(
        entity_type: Annotated[str, Field(description="Тип сущности: contact или company")],
        primary_id: Annotated[int, Field(description="Основная запись")],
        duplicate_id: Annotated[int, Field(description="Запись-дубль")],
        field_rules: Annotated[
            dict[str, Any] | None,
            Field(description="Правила полей: field -> primary или duplicate"),
        ] = None,
        confirm: Annotated[bool, Field(description="Подтверждение слияния")] = False,
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для слияния дублей требуется confirm=true",
                {"primary_id": primary_id, "duplicate_id": duplicate_id},
            )
        return await service.merge_duplicates(
            entity_type=entity_type,
            primary_id=primary_id,
            duplicate_id=duplicate_id,
            field_rules=field_rules,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="История слияний дублей.")
    async def list_merges(
        entity_type: Annotated[str | None, Field(description="Тип сущности")] = None,
        entity_id: Annotated[int | None, Field(description="Идентификатор записи")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_merges(
            entity_type=entity_type,
            entity_id=entity_id,
            cursor=cursor,
            limit=limit,
        )
