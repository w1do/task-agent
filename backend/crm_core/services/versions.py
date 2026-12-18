from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NotFound, ValidationError
from ..models import Collection, CollectionVersion
from .audit import Actor
from .schema_sim import SimCollection

if TYPE_CHECKING:
    from ..models import Draft


def snapshot_payload(sim: SimCollection, version: int) -> dict[str, Any]:
    payload = sim.payload()
    ordered = sorted(sim.fields, key=lambda entry: (entry.order, entry.key))
    payload["fields"] = [
        {**item.payload(), "field_id": item.field_id}
        for item in ordered
    ]
    payload["schema_version"] = version
    return payload


def write_version(
    session: AsyncSession,
    *,
    collection_id: int,
    version: int,
    sim: SimCollection,
    operation: str,
    actor: Actor,
) -> CollectionVersion:
    row = CollectionVersion(
        collection_id=collection_id,
        version=version,
        snapshot=snapshot_payload(sim, version),
        operation=operation,
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
    )
    session.add(row)
    return row


async def list_versions(session: AsyncSession, collection: Collection) -> list[CollectionVersion]:
    return list(
        (await session.scalars(
            select(CollectionVersion)
            .where(CollectionVersion.collection_id == collection.id)
            .order_by(CollectionVersion.version.desc()),
        )).all(),
    )


async def get_version(session: AsyncSession, collection: Collection, version: int) -> CollectionVersion:
    row = await session.scalar(
        select(CollectionVersion).where(
            CollectionVersion.collection_id == collection.id,
            CollectionVersion.version == version,
        ),
    )
    if row is None:
        raise NotFound(
            f"Версия {version} коллекции «{collection.slug}» не найдена",
            details={"collection": collection.slug, "version": version},
        )
    return row


def serialize_version(row: CollectionVersion) -> dict[str, Any]:
    return {
        "id": row.id,
        "version": row.version,
        "operation": row.operation,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "snapshot": row.snapshot,
    }


def _field_changes(field: Any, spec: dict[str, Any]) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if spec.get("label") != field.label:
        changes["label"] = spec.get("label")
    if spec.get("type") != field.type:
        changes["type"] = spec.get("type")
    if bool(spec.get("required", False)) != field.required:
        changes["required"] = bool(spec.get("required", False))
    if (spec.get("config") or {}) != (field.config or {}):
        changes["config"] = spec.get("config") or {}
    if spec.get("order") is not None and spec.get("order") != field.order:
        changes["order"] = spec.get("order")
    return changes


def build_rollback_operations(collection: Collection, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    slug = collection.slug
    snapshot_slug = str(snapshot.get("slug") or slug)
    target_slug = snapshot_slug
    operations: list[dict[str, Any]] = []
    if snapshot_slug != slug:
        operations.append(
            {
                "op": "rename_collection",
                "slug": slug,
                "new_slug": snapshot_slug,
            },
        )
    meta: dict[str, Any] = {}
    for attribute in ("name", "description", "icon"):
        if snapshot.get(attribute) != getattr(collection, attribute):
            meta[attribute] = snapshot.get(attribute)
    if meta:
        operations.append({"op": "update_collection", "slug": target_slug, **meta})
    if (snapshot.get("view") or {}) != (collection.view or {}):
        operations.append(
            {"op": "set_view", "slug": target_slug, "view": snapshot.get("view") or {}},
        )

    target_fields = {item["key"]: item for item in snapshot.get("fields") or []}
    current_fields = {item.key: item for item in collection.fields}
    current_by_id = {item.id: item for item in collection.fields}
    matched_current: set[str] = set()
    for key, spec in sorted(target_fields.items(), key=lambda pair: pair[1].get("order", 0)):
        if key in current_fields:
            field = current_fields[key]
            matched_current.add(key)
            changes = _field_changes(field, spec)
            if changes:
                operations.append({"op": "update_field", "slug": target_slug, "key": key, **changes})
            continue
        rename_source = None
        field_id = spec.get("field_id")
        if isinstance(field_id, int):
            candidate = current_by_id.get(field_id)
            if (
                candidate is not None
                and candidate.key not in target_fields
                and candidate.key not in matched_current
            ):
                rename_source = candidate
        if rename_source is not None:
            matched_current.add(rename_source.key)
            operations.append(
                {
                    "op": "rename_field",
                    "slug": target_slug,
                    "key": rename_source.key,
                    "new_key": key,
                },
            )
            changes = _field_changes(rename_source, spec)
            if changes:
                operations.append({"op": "update_field", "slug": target_slug, "key": key, **changes})
            continue
        operations.append(
            {
                "op": "add_field",
                "slug": target_slug,
                "key": key,
                "label": spec.get("label") or key,
                "type": spec["type"],
                "required": bool(spec.get("required", False)),
                "config": spec.get("config") or {},
                "order": spec.get("order", 0),
            },
        )

    for key in current_fields:
        if key in target_fields or key in matched_current:
            continue
        operations.append({"op": "remove_field", "slug": target_slug, "key": key})
    return operations


async def create_rollback_draft(
    session: AsyncSession,
    ctx: Any,
    principal: Any,
    collection: Collection,
    version: int,
) -> Draft:
    from . import drafts as drafts_service

    row = await get_version(session, collection, version)
    operations = build_rollback_operations(collection, row.snapshot or {})
    if not operations:
        raise ValidationError(
            "Схема уже соответствует выбранной версии",
            details={"collection": collection.slug, "version": version},
        )
    return await drafts_service.create_draft(
        session,
        ctx,
        principal,
        operations=operations,
        base_version=collection.schema_version,
        note=f"Откат коллекции «{collection.slug}» к версии {version}",
        rollback_version=version,
    )
