from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..errors import NotFound
from ..fields.registry import ModuleRegistry
from ..models import Collection, Field
from ..security import Principal
from . import access


async def get_by_slug(session: AsyncSession, slug: str) -> Collection:
    collection = await session.scalar(
        select(Collection).where(Collection.slug == slug).options(selectinload(Collection.fields)),
    )
    if collection is None:
        raise NotFound(f"Коллекция «{slug}» не найдена", details={"collection": slug})
    return collection


async def list_collections(session: AsyncSession, principal: Principal) -> list[Collection]:
    allowed = await access.visible_collection_ids(session, principal)
    collections = list(
        (await session.scalars(
            select(Collection).order_by(Collection.name).options(selectinload(Collection.fields)),
        )).all(),
    )
    if allowed is None:
        return collections
    return [collection for collection in collections if collection.id in allowed]


def serialize_field(field: Field, registry: ModuleRegistry) -> dict[str, Any]:
    module = registry.get(field.type)
    module_payload: dict[str, Any] = {"name": field.type, "status": "missing"}
    if module is not None:
        module_payload = {
            "name": module.name,
            "status": module.status,
            "title": module.title,
            "version": module.version,
            "input_component": module.manifest.input_component if module.manifest else None,
            "error": module.error,
        }
    return {
        "id": field.id,
        "key": field.key,
        "label": field.label,
        "type": field.type,
        "required": field.required,
        "config": field.config or {},
        "ui_schema": registry.ui_schema(field.type, field.config or {}),
        "order": field.order,
        "module": module_payload,
    }


def serialize_collection(
    collection: Collection,
    registry: ModuleRegistry,
    allowed_fields: set[str] | None = None,
) -> dict[str, Any]:
    fields = [
        field
        for field in collection.fields
        if allowed_fields is None or field.key in allowed_fields
    ]
    return {
        "id": collection.id,
        "slug": collection.slug,
        "name": collection.name,
        "description": collection.description,
        "icon": collection.icon,
        "view": collection.view or {},
        "schema_version": collection.schema_version,
        "created_at": collection.created_at.isoformat() if collection.created_at else None,
        "updated_at": collection.updated_at.isoformat() if collection.updated_at else None,
        "fields": [serialize_field(field, registry) for field in fields],
    }
