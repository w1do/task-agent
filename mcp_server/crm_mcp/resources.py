"""MCP resources: data model, module registry, safe changes, catalog and collection schemas."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ResourceError, ToolError

from .core_client import CoreClient
from .errors import error_code, error_message
from .rules import DATA_MODEL_MD, SAFE_CHANGES_MD


def _read_error(exc: ToolError) -> ResourceError:
    return ResourceError(
        json.dumps(
            {"error": {"code": error_code(exc), "message": error_message(exc), "details": {}}},
            ensure_ascii=False,
        ),
    )


async def _json(client: CoreClient, path: str) -> str:
    try:
        payload: Any = await client.request("GET", path)
    except ToolError as exc:
        raise _read_error(exc) from exc
    return json.dumps(payload, ensure_ascii=False, indent=2)


async def _text(client: CoreClient, path: str) -> str:
    try:
        text: str = await client.request("GET", path, expect="text")
    except ToolError as exc:
        raise _read_error(exc) from exc
    return text


def register(mcp: FastMCP, client: CoreClient) -> None:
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
        return await _json(client, "/api/modules")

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
        return await _text(client, "/api/catalog.md")

    @mcp.resource(
        "crm://collections/{slug}",
        name="collection-schema",
        title="Схема коллекции",
        description="JSON-схема коллекции по её slug",
        mime_type="application/json",
    )
    async def collection_schema(slug: str) -> str:
        return await _json(client, f"/api/collections/{slug}")
