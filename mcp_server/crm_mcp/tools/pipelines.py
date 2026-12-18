from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Воронки со стадиями, порядком и правилами переходов.")
    async def list_pipelines(
        trash: Annotated[bool, Field(description="Показать удалённые воронки")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_pipelines(trash=trash, cursor=cursor, limit=limit)

    @mcp.tool(description="Воронка по идентификатору со стадиями и переходами.")
    async def get_pipeline(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
    ) -> dict[str, Any]:
        return await service.get_pipeline(pipeline_id)

    @mcp.tool(description="Создать воронку со стадиями и правилами переходов.")
    async def create_pipeline(
        data: Annotated[dict[str, Any], Field(description="Поля воронки и стадии")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_pipeline(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Изменить название, воронку по умолчанию или правила переходов.")
    async def update_pipeline(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля воронки")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_pipeline(
            pipeline_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Мягко удалить воронку; требуется confirm=true.")
    async def delete_pipeline(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления воронки требуется confirm=true",
                {"pipeline_id": pipeline_id},
            )
        return await service.delete_pipeline(pipeline_id)

    @mcp.tool(description="Добавить стадию в воронку.")
    async def create_pipeline_stage(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
        data: Annotated[dict[str, Any], Field(description="Поля стадии")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_pipeline_stage(
            pipeline_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Изменить стадию воронки: порядок, тип, вероятность, обязательные поля.")
    async def update_pipeline_stage(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
        stage_id: Annotated[int, Field(description="Идентификатор стадии")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля стадии")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_pipeline_stage(
            pipeline_id,
            stage_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Удалить стадию воронки; требуется confirm=true.")
    async def delete_pipeline_stage(
        pipeline_id: Annotated[int, Field(description="Идентификатор воронки")],
        stage_id: Annotated[int, Field(description="Идентификатор стадии")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления стадии требуется confirm=true",
                {"pipeline_id": pipeline_id, "stage_id": stage_id},
            )
        return await service.delete_pipeline_stage(pipeline_id, stage_id)
