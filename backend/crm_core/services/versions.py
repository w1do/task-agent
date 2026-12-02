"""Schema version snapshots and rollback draft construction."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import NotFound, ValidationError
from ..models import Collection, CollectionVersion
from .audit import Actor
from .schema_sim import SimCollection


def snapshot_payload(sim: SimCollection, version: int) -> dict[str, Any]:
    payload = sim.payload()
    payload["schema_version"] = version
    return payload


def write_version(
    session: Session,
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


def list_versions(session: Session, collection: Collection) -> list[CollectionVersion]:
    return list(
        session.scalars(
            select(CollectionVersion)
            .where(CollectionVersion.collection_id == collection.id)
            .order_by(CollectionVersion.version.desc()),
        ).all(),
    )


def get_version(session: Session, collection: Collection, version: int) -> CollectionVersion:
    row = session.scalar(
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


def build_rollback_operations(collection: Collection, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    slug = collection.slug
    operations: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    for attribute in ("name", "description", "icon"):
        if snapshot.get(attribute) != getattr(collection, attribute):
            meta[attribute] = snapshot.get(attribute)
    if meta:
        operations.append({"op": "update_collection", "slug": slug, **meta})
    if (snapshot.get("view") or {}) != (collection.view or {}):
        operations.append({"op": "set_view", "slug": slug, "view": snapshot.get("view") or {}})

    target_fields = {item["key"]: item for item in snapshot.get("fields") or []}
    current_fields = {item.key: item for item in collection.fields}
    for key, spec in sorted(target_fields.items(), key=lambda pair: pair[1].get("order", 0)):
        if key not in current_fields:
            operations.append(
                {
                    "op": "add_field",
                    "slug": slug,
                    "key": key,
                    "label": spec.get("label") or key,
                    "type": spec["type"],
                    "required": bool(spec.get("required", False)),
                    "config": spec.get("config") or {},
                    "order": spec.get("order", 0),
                },
            )
            continue
        field = current_fields[key]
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
        if changes:
            operations.append({"op": "update_field", "slug": slug, "key": key, **changes})

    for key in current_fields:
        if key not in target_fields:
            operations.append({"op": "remove_field", "slug": slug, "key": key})
    return operations


def create_rollback_draft(
    session: Session,
    ctx: Any,
    principal: Any,
    collection: Collection,
    version: int,
):  # noqa: ANN201 - returns Draft, imported lazily to avoid a cycle
    from . import drafts as drafts_service

    row = get_version(session, collection, version)
    operations = build_rollback_operations(collection, row.snapshot or {})
    if not operations:
        raise ValidationError(
            "Схема уже соответствует выбранной версии",
            details={"collection": collection.slug, "version": version},
        )
    return drafts_service.create_draft(
        session,
        ctx,
        principal,
        operations=operations,
        base_version=collection.schema_version,
        note=f"Откат коллекции «{collection.slug}» к версии {version}",
    )
