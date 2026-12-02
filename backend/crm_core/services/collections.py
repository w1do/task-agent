"""Collection metadata reads and payload serialization."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import NotFound
from ..fields.registry import ModuleRegistry
from ..models import Collection, Field
from ..security import Principal
from . import access


def get_by_slug(session: Session, slug: str) -> Collection:
    collection = session.scalar(select(Collection).where(Collection.slug == slug))
    if collection is None:
        raise NotFound(f"Коллекция «{slug}» не найдена", details={"collection": slug})
    return collection


def list_collections(session: Session, principal: Principal) -> list[Collection]:
    allowed = access.visible_collection_ids(session, principal)
    collections = list(session.scalars(select(Collection).order_by(Collection.name)).all())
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
        "order": field.order,
        "module": module_payload,
    }


def serialize_collection(collection: Collection, registry: ModuleRegistry) -> dict[str, Any]:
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
        "fields": [serialize_field(field, registry) for field in collection.fields],
    }
