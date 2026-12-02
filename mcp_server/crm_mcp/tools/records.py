"""Tools for record CRUD, filters, search and pagination."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..core_client import CoreClient


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def list_records(
        slug: str,
        filters: Annotated[
            list[str] | None,
            Field(description="Фильтры key:op:value, op = eq|ne|contains|gt|gte|lt|lte"),
        ] = None,
        q: Annotated[str | None, Field(description="Полнотекстовый поиск по данным записи")] = None,
        sort: Annotated[
            str | None,
            Field(description="Сортировка: ключи через запятую, '-' — убывание"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        """Записи коллекции с фильтрами, поиском, сортировкой и пагинацией."""
        params: list[tuple[str, Any]] = [("filter", raw_filter) for raw_filter in filters or []]
        if q:
            params.append(("q", q))
        if sort:
            params.append(("sort", sort))
        params.extend([("limit", limit), ("offset", offset)])
        return await client.request("GET", f"/api/collections/{slug}/records", params=params)

    @mcp.tool()
    async def get_record(slug: str, record_id: int) -> dict[str, Any]:
        """Одна запись коллекции по идентификатору."""
        return await client.request("GET", f"/api/collections/{slug}/records/{record_id}")

    @mcp.tool()
    async def create_record(slug: str, data: dict[str, Any]) -> dict[str, Any]:
        """Создать запись в коллекции; значения валидируются модулями полей."""
        return await client.request("POST", f"/api/collections/{slug}/records", json=data)

    @mcp.tool()
    async def update_record(slug: str, record_id: int, data: dict[str, Any]) -> dict[str, Any]:
        """Частично обновить запись: меняются только переданные поля."""
        return await client.request(
            "PATCH",
            f"/api/collections/{slug}/records/{record_id}",
            json=data,
        )

    @mcp.tool()
    async def delete_record(slug: str, record_id: int) -> dict[str, Any]:
        """Удалить запись коллекции."""
        await client.request("DELETE", f"/api/collections/{slug}/records/{record_id}")
        return {"deleted": True, "slug": slug, "record_id": record_id}

    @mcp.tool()
    async def search_records(
        query: str,
        collections: Annotated[
            list[str] | None,
            Field(description="Слаги коллекций; по умолчанию поиск по всем коллекциям"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 20,
    ) -> dict[str, Any]:
        """Полнотекстовый поиск записей по одной или всем коллекциям."""
        slugs = list(collections or [])
        if not slugs:
            listing = await client.request("GET", "/api/collections")
            slugs = [item["slug"] for item in listing.get("items", [])]
        found: list[dict[str, Any]] = []
        total = 0
        for slug in slugs:
            payload = await client.request(
                "GET",
                f"/api/collections/{slug}/records",
                params=[("q", query), ("limit", limit)],
            )
            items = payload.get("items", [])
            collection_total = int(payload.get("total", len(items)))
            total += collection_total
            if items:
                found.append({"slug": slug, "total": collection_total, "items": items})
        return {"query": query, "total": total, "collections": found}
