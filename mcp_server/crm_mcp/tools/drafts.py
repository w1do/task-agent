from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService
from .common import create_draft_flow, describe_draft


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Создать черновик из операций или raw JSON и получить превью.

        Передайте ровно одно из operations/raw. Данные не меняются до apply_draft.
        """,
    )
    async def create_draft(
        operations: Annotated[
            list[dict[str, Any]] | None,
            Field(description="Список операций схемы (create_collection, add_field, ...)"),
        ] = None,
        raw: Annotated[
            str | None,
            Field(description="Сырой JSON: массив операций или объект с ключом operations"),
        ] = None,
        base_version: Annotated[
            int | None,
            Field(description="Ожидаемая версия схемы коллекции для оптимистической блокировки"),
        ] = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if operations is None and raw is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте operations или raw",
                {"operations": None, "raw": None},
            )
        if operations is not None and raw is not None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте только одно из operations или raw",
                {"operations": "...", "raw": "..."},
            )
        return await create_draft_flow(
            service,
            operations=operations,
            raw=raw,
            base_version=base_version,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Черновики изменений, новые сверху.""",
    )
    async def list_drafts(
        status: Annotated[
            str | None,
            Field(description="Фильтр по статусу: pending, invalid, applied, rejected"),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_drafts(status=status, cursor=cursor, limit=limit)

    @mcp.tool(
        description="""Черновик по идентификатору: операции, ошибки, статус и результат.""",
    )
    async def get_draft(draft_id: int) -> dict[str, Any]:
        return await service.get_draft(draft_id)

    @mcp.tool(
        description="""Превью черновика: классификация, diff, предупреждения, ошибки и будущая схема.""",
    )
    async def preview_draft(draft_id: int) -> dict[str, Any]:
        payload = await service.preview_draft(draft_id)
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(service, draft, preview=payload.get("preview"))

    @mcp.tool(
        description="""Исправить черновик: заменить операции или raw JSON и пересчитать превью.""",
    )
    async def edit_draft(
        draft_id: int,
        operations: Annotated[list[dict[str, Any]] | None, Field(description="Новый список операций")] = None,
        raw: Annotated[str | None, Field(description="Новый raw JSON с операциями")] = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if operations is None and raw is None and note is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте operations, raw или note",
                {"draft_id": draft_id},
            )
        draft = await service.edit_draft(
            draft_id,
            operations=operations,
            raw=raw,
            note=note,
        )
        return await describe_draft(service, draft)

    @mcp.tool(
        description="""Применить черновик. Деструктивные изменения требуют confirm_destructive=true.

        Перед деструктивными операциями (удаление поля или коллекции, смена типа поля) ядро снимает
        снапшот записей затронутой коллекции; смена типа мигрирует значения обработчиком модуля.
        """,
    )
    async def apply_draft(
        draft_id: int,
        confirm_destructive: Annotated[
            bool,
            Field(description="Подтверждение деструктивных изменений (удаление, смена типа)"),
        ] = False,
    ) -> dict[str, Any]:
        payload = await service.apply_draft(
            draft_id,
            confirm_destructive=confirm_destructive,
        )
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return {
            "applied": True,
            "draft": draft,
            "result": payload.get("result") if isinstance(payload, dict) else None,
            "message": "Черновик применён; изменения записаны в журнал аудита и доступны в навигации.",
        }

    @mcp.tool(
        description="""Отклонить черновик, не меняя данные.""",
    )
    async def reject_draft(draft_id: int, reason: str | None = None) -> dict[str, Any]:
        return await service.reject_draft(draft_id, reason=reason)

    @mcp.tool(
        description=(
            'Сгенерировать черновик коллекции по текстовому запросу (поля, представление, пункт '
            'меню).\n\n        Результат — черновик и превью; примените его через apply_draft после '
            'проверки.\n        '
        ),
    )
    async def generate_schema_from_text(
        prompt: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        payload = await service.generate_schema(
            prompt,
            idempotency_key=idempotency_key,
        )
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(service, draft, preview=payload.get("preview"))
