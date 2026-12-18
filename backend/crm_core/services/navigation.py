from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..context import AppContext
from ..models import Collection, MenuItem
from ..security import Principal
from . import access
from . import collections as collections_service


async def build(session: AsyncSession, ctx: AppContext, principal: Principal) -> dict[str, Any]:
    registry = ctx.registry
    rows = (await session.scalars(select(Collection).options(selectinload(Collection.fields)))).all()
    collections = {collection.id: collection for collection in rows}
    allowed = await access.visible_collection_ids(session, principal)
    flags = await access.permission_flags(session, principal)

    def grants(collection_id: int) -> tuple[bool, bool]:
        if flags is None:
            return True, True
        return flags.get(collection_id, (False, False))

    visible = {
        collection_id: collection
        for collection_id, collection in collections.items()
        if allowed is None or collection_id in allowed
    }
    items = list(await session.scalars(select(MenuItem).order_by(MenuItem.order, MenuItem.id)))
    warnings: list[dict[str, Any]] = []

    nodes: dict[int, dict[str, Any]] = {}
    for item in items:
        collection = collections.get(item.collection_id) if item.collection_id is not None else None
        if item.collection_id is not None and collection is None:
            warnings.append(
                {
                    "code": "INVALID_REFERENCE",
                    "menu_item_id": item.id,
                    "label": item.label,
                    "collection_id": item.collection_id,
                    "message": "Пункт меню ссылается на несуществующую коллекцию",
                },
            )
            continue
        if collection is not None and collection.id not in visible:
            continue
        if collection is not None:
            can_read, can_write = grants(collection.id)
        else:
            can_read, can_write = True, False
        nodes[item.id] = {
            "id": item.id,
            "label": item.label,
            "icon": item.icon,
            "order": item.order,
            "collection_slug": collection.slug if collection is not None else None,
            "can_read": can_read,
            "can_write": can_write,
            "children": [],
        }

    roots: list[dict[str, Any]] = []
    for item in items:
        node = nodes.get(item.id)
        if node is None:
            continue
        parent = nodes.get(item.parent_id) if item.parent_id is not None else None
        if parent is None:
            roots.append(node)
        else:
            parent["children"].append(node)

    roots = _prune(roots)

    trails: dict[str, list[dict[str, Any]]] = {}

    def walk(nodes_to_walk: list[dict[str, Any]], trail: list[dict[str, Any]]) -> None:
        for node in nodes_to_walk:
            current = [*trail, node]
            if node["collection_slug"]:
                trails.setdefault(node["collection_slug"], current)
            walk(node["children"], current)

    walk(roots, [])

    sections = []
    for collection in sorted(visible.values(), key=lambda item: item.name):
        allowed_fields = await access.allowed_fields(
            session,
            principal,
            collection,
            write=False,
        )
        trail = trails.get(collection.slug, [])
        breadcrumbs = [{"label": "Главная", "href": "/", "collection_slug": None}]
        for node in trail:
            breadcrumbs.append(
                {
                    "label": node["label"],
                    "href": f"/c/{node['collection_slug']}" if node["collection_slug"] else "/",
                    "collection_slug": node["collection_slug"],
                },
            )
        if not trail:
            breadcrumbs.append(
                {
                    "label": collection.name,
                    "href": f"/c/{collection.slug}",
                    "collection_slug": collection.slug,
                },
            )
        can_read, can_write = grants(collection.id)
        sections.append(
            {
                "id": collection.id,
                "slug": collection.slug,
                "name": collection.name,
                "description": collection.description,
                "icon": collection.icon,
                "view": collection.view or {},
                "schema_version": collection.schema_version,
                "can_read": can_read,
                "can_write": can_write,
                "fields": [
                    collections_service.serialize_field(field, registry)
                    for field in collection.fields
                    if allowed_fields is None or field.key in allowed_fields
                ],
                "breadcrumbs": breadcrumbs,
            },
        )

    return {"menu": roots, "sections": sections, "warnings": warnings}


def _prune(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for node in nodes:
        node["children"] = _prune(node["children"])
        if node["collection_slug"] is None and not node["children"]:
            continue
        result.append(node)
    return result
