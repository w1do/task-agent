from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ResourceError, ToolError

from .errors import error_code, error_message
from .rules import DATA_MODEL_MD, SAFE_CHANGES_MD
from .service.base import CrmService


def _read_error(exc: ToolError) -> ResourceError:
    return ResourceError(
        json.dumps(
            {"error": {"code": error_code(exc), "message": error_message(exc), "details": {}}},
            ensure_ascii=False,
        ),
    )


def _json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.resource(
        "crm://data-model",
        name="data-model",
        title="Модель данных ЦРМ",
        description="Коллекции, поля, записи, операции черновика и конвейер изменений",
        mime_type="text/markdown",
    )
    async def data_model() -> str:
        return DATA_MODEL_MD

    @mcp.resource(
        "crm://modules",
        name="modules",
        title="Реестр модулей полей",
        description="Активные и отклонённые модули полей из ядра (JSON)",
        mime_type="application/json",
    )
    async def modules() -> str:
        try:
            return _json(await service.list_modules())
        except ToolError as exc:
            raise _read_error(exc) from exc

    @mcp.resource(
        "crm://safe-changes",
        name="safe-changes",
        title="Правила безопасных изменений",
        description="Аддитивные и деструктивные изменения, подтверждение, версии, идемпотентность",
        mime_type="text/markdown",
    )
    async def safe_changes() -> str:
        return SAFE_CHANGES_MD

    @mcp.resource(
        "crm://catalog",
        name="catalog",
        title="Автокаталог ЦРМ",
        description="catalog.md ядра: коллекции, поля и модули из метаданных",
        mime_type="text/markdown",
    )
    async def catalog() -> str:
        try:
            payload = await service.get_catalog(markdown=True)
        except ToolError as exc:
            raise _read_error(exc) from exc
        return str(payload.get("markdown", ""))

    @mcp.resource(
        "crm://collections/{slug}",
        name="collection-schema",
        title="Схема коллекции",
        description="JSON-схема коллекции по её slug",
        mime_type="application/json",
    )
    async def collection_schema(slug: str) -> str:
        try:
            return _json(await service.get_collection_schema(slug))
        except ToolError as exc:
            raise _read_error(exc) from exc
