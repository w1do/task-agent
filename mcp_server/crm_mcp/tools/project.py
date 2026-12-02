"""Project navigation tools: describe the project, search docs and read the catalog."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..config import REPO_ROOT
from ..core_client import CoreClient
from ..errors import error_code
from ..rules import SAFE_CHANGE_RULES
from ..version import SUPPORTED_CORE

DOCS_DIR = REPO_ROOT / "docs"
AGENTS_FILE = REPO_ROOT / "AGENTS.md"
CATALOG_SOURCE = "crm://catalog (каталог коллекций и модулей из ядра)"


def _trim(text: str, limit: int = 300) -> str:
    stripped = " ".join(text.split())
    return stripped if len(stripped) <= limit else f"{stripped[:limit]}…"


def _local_documents() -> list[tuple[str, str]]:
    """Read ``AGENTS.md`` and ``docs/*.md``; a missing or empty ``docs/`` yields fewer sources."""
    paths = [AGENTS_FILE]
    if DOCS_DIR.is_dir():
        paths.extend(sorted(DOCS_DIR.rglob("*.md")))
    documents: list[tuple[str, str]] = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            documents.append((path.relative_to(REPO_ROOT).as_posix(), path.read_text(encoding="utf-8")))
        except OSError:
            continue
    return documents


async def _catalog_document(client: CoreClient) -> tuple[tuple[str, str] | None, str | None]:
    try:
        text = await client.request("GET", "/api/catalog.md", expect="text")
    except ToolError as exc:
        return None, error_code(exc)
    return (CATALOG_SOURCE, text), None


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def describe_project() -> dict[str, Any]:
        """Описание проекта: версия ядра, коллекции, модули полей, настройки и правила изменений."""
        meta = await client.request("GET", "/api/meta")
        collections = await client.request("GET", "/api/collections")
        modules = await client.request("GET", "/api/modules")
        settings = await client.request("GET", "/api/settings")
        return {
            "core": {
                "url": client.base_url,
                "version": meta.get("core_version"),
                "api_version": meta.get("api_version"),
                "supported_core": SUPPORTED_CORE,
                "status": meta.get("status"),
            },
            "auto_mode": settings.get("auto_mode"),
            "collections": [
                {
                    "slug": item.get("slug"),
                    "name": item.get("name"),
                    "schema_version": item.get("schema_version"),
                    "fields": [field.get("key") for field in item.get("fields", [])],
                }
                for item in collections.get("items", [])
            ],
            "modules": {
                "active": modules.get("active", []),
                "rejected": modules.get("rejected", []),
            },
            "rules": list(SAFE_CHANGE_RULES),
            "hints": {
                "data_model": "crm://data-model",
                "safe_changes": "crm://safe-changes",
                "docs": "search_docs(query)",
                "catalog": "get_catalog()",
            },
        }

    @mcp.tool()
    async def search_docs(
        query: Annotated[str, Field(description="Строка поиска (без учёта регистра)")],
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        """Поиск по документации проекта (docs/*.md, AGENTS.md) и каталогу ядра.

        Если документации нет (например, сервис развёрнут без репозитория), возвращается пустой
        список совпадений без ошибки.
        """
        documents = _local_documents()
        catalog, catalog_error = await _catalog_document(client)
        if catalog is not None:
            documents.append(catalog)
        needle = query.strip().lower()
        matches: list[dict[str, Any]] = []
        if needle:
            for source, text in documents:
                for number, line in enumerate(text.splitlines(), start=1):
                    if needle in line.lower():
                        matches.append({"source": source, "line": number, "text": _trim(line)})
                        if len(matches) >= limit:
                            break
                if len(matches) >= limit:
                    break
        return {
            "query": query,
            "matches": matches,
            "documents": [source for source, _ in documents],
            "catalog_error": catalog_error,
        }

    @mcp.tool()
    async def get_catalog(markdown: bool = False) -> dict[str, Any]:
        """Автокаталог коллекций, полей и модулей, собранный ядром из метаданных."""
        if markdown:
            return {"markdown": await client.request("GET", "/api/catalog.md", expect="text")}
        return {"catalog": await client.request("GET", "/api/catalog")}
