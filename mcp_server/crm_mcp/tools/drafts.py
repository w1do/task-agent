"""Tools for the draft pipeline: generate, create, preview, edit, apply, reject."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..core_client import CoreClient
from ..errors import raise_tool_error
from .common import compact, create_draft_flow, describe_draft


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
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
        """Создать черновик из операций или raw JSON и получить превью.

        Передайте ровно одно из operations/raw. Данные не меняются до apply_draft.
        """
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
            client,
            operations=operations,
            raw=raw,
            base_version=base_version,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def list_drafts(
        status: Annotated[
            str | None,
            Field(description="Фильтр по статусу: pending, invalid, applied, rejected"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        """Черновики изменений, новые сверху."""
        params = compact(status=status)
        params.update({"limit": limit, "offset": offset})
        return await client.request("GET", "/api/drafts", params=params)

    @mcp.tool()
    async def get_draft(draft_id: int) -> dict[str, Any]:
        """Черновик по идентификатору: операции, ошибки, статус и результат."""
        return await client.request("GET", f"/api/drafts/{draft_id}")

    @mcp.tool()
    async def preview_draft(draft_id: int) -> dict[str, Any]:
        """Превью черновика: классификация, diff, предупреждения, ошибки и будущая схема."""
        payload = await client.request("GET", f"/api/drafts/{draft_id}/preview")
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(client, draft, preview=payload.get("preview"))

    @mcp.tool()
    async def edit_draft(
        draft_id: int,
        operations: Annotated[list[dict[str, Any]] | None, Field(description="Новый список операций")] = None,
        raw: Annotated[str | None, Field(description="Новый raw JSON с операциями")] = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Исправить черновик: заменить операции или raw JSON и пересчитать превью."""
        if operations is None and raw is None and note is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте operations, raw или note",
                {"draft_id": draft_id},
            )
        body = compact(operations=operations, raw=raw, note=note)
        draft = await client.request("PATCH", f"/api/drafts/{draft_id}", json=body)
        return await describe_draft(client, draft)

    @mcp.tool()
    async def apply_draft(
        draft_id: int,
        confirm_destructive: Annotated[
            bool,
            Field(description="Подтверждение деструктивных изменений (удаление, смена типа)"),
        ] = False,
    ) -> dict[str, Any]:
        """Применить черновик. Деструктивные изменения требуют confirm_destructive=true."""
        payload = await client.request(
            "POST",
            f"/api/drafts/{draft_id}/apply",
            json={"confirm_destructive": confirm_destructive},
        )
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return {
            "applied": True,
            "draft": draft,
            "result": payload.get("result") if isinstance(payload, dict) else None,
            "message": "Черновик применён; изменения записаны в журнал аудита и доступны в навигации.",
        }

    @mcp.tool()
    async def reject_draft(draft_id: int, reason: str | None = None) -> dict[str, Any]:
        """Отклонить черновик, не меняя данные."""
        return await client.request(
            "POST",
            f"/api/drafts/{draft_id}/reject",
            json=compact(reason=reason),
        )

    @mcp.tool()
    async def generate_schema_from_text(
        prompt: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Сгенерировать черновик коллекции по текстовому запросу (поля, представление, пункт меню).

        Результат — черновик и превью; примените его через apply_draft после проверки.
        """
        payload = await client.request(
            "POST",
            "/api/schema/generate",
            json=compact(prompt=prompt, idempotency_key=idempotency_key),
        )
        draft = payload.get("draft", {}) if isinstance(payload, dict) else {}
        return await describe_draft(client, draft, preview=payload.get("preview"))
