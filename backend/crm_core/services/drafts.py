"""Draft mutation pipeline: create, preview, patch, apply, reject and rollback."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import (
    ConfirmationRequired,
    CrmError,
    DraftStateConflict,
    IdempotencyConflict,
    NotFound,
    ValidationError,
    VersionConflict,
)
from ..models import Collection, CollectionPermission, Draft, Field, MenuItem, Record, utcnow
from ..security import Principal
from . import audit
from . import settings as settings_service
from . import versions as versions_service
from .schema_sim import (
    SimCollection,
    SimState,
    apply_operations,
    compute_diff,
    compute_warnings,
    load_state,
    normalize_operations,
)

COLLECTION_TARGET_OPS = {
    "update_collection",
    "delete_collection",
    "add_field",
    "update_field",
    "remove_field",
    "set_view",
    "set_permission",
}


@dataclass
class Preview:
    classification: str
    diff: list[dict[str, Any]]
    warnings: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    state: SimState

    def to_dict(self) -> dict[str, Any]:
        proposed: dict[str, Any] = {}
        for slug in sorted({change["collection"] for change in self.diff if change.get("collection")}):
            sim = self.state.collections.get(slug)
            if sim is None:
                continue
            proposed[slug] = None if sim.deleted else sim.payload()
        return {
            "classification": self.classification,
            "changes": len(self.diff),
            "diff": self.diff,
            "warnings": self.warnings,
            "errors": self.errors,
            "proposed": proposed,
        }


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_raw(raw_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return [], [
            {
                "code": "INVALID_JSON",
                "message": f"Невалидный JSON: {exc.msg}",
                "details": {"line": exc.lineno, "column": exc.colno},
            },
        ]
    candidate = payload
    if isinstance(payload, dict) and "op" in payload:
        candidate = [payload]
    elif isinstance(payload, dict):
        candidate = payload.get("operations")
    if not isinstance(candidate, list):
        return [], [
            {
                "code": "INVALID_JSON",
                "message": "Ожидается JSON-массив операций или объект с ключом operations",
                "details": {"type": type(payload).__name__},
            },
        ]
    return normalize_operations(candidate)


def _target_collections(session: Session, operations: list[dict[str, Any]]) -> list[Collection]:
    slugs = {
        operation.get("slug")
        for operation in operations
        if operation.get("op") in COLLECTION_TARGET_OPS and operation.get("slug")
    }
    if not slugs:
        return []
    return list(session.scalars(select(Collection).where(Collection.slug.in_(sorted(slugs)))).all())


def _derive_base_version(session: Session, operations: list[dict[str, Any]]) -> int | None:
    targets = _target_collections(session, operations)
    if len(targets) == 1:
        return targets[0].schema_version
    return None


def serialize_draft(draft: Draft) -> dict[str, Any]:
    return {
        "id": draft.id,
        "status": draft.status,
        "operations": draft.operations or [],
        "raw_text": draft.raw_text,
        "base_version": draft.base_version,
        "collection_id": draft.collection_id,
        "idempotency_key": draft.idempotency_key,
        "errors": draft.errors or [],
        "result": draft.result,
        "note": draft.note,
        "actor_type": draft.actor_type,
        "actor_id": draft.actor_id,
        "created_at": _iso(draft.created_at),
        "updated_at": _iso(draft.updated_at),
        "applied_at": _iso(draft.applied_at),
        "applied_version": draft.applied_version,
        "rejected_at": _iso(draft.rejected_at),
    }


def get_draft(session: Session, draft_id: int) -> Draft:
    draft = session.get(Draft, draft_id)
    if draft is None:
        raise NotFound(f"Черновик {draft_id} не найден", details={"draft_id": draft_id})
    return draft


def list_drafts(
    session: Session,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Draft]:
    statement = select(Draft)
    if status:
        statement = statement.where(Draft.status == status)
    statement = statement.order_by(Draft.id.desc()).limit(min(limit, 200)).offset(max(offset, 0))
    return list(session.scalars(statement).all())


def count_drafts(session: Session, *, status: str | None = None) -> int:
    statement = select(func.count()).select_from(Draft)
    if status:
        statement = statement.where(Draft.status == status)
    return int(session.scalar(statement) or 0)


def create_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    base_version: int | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
    auto: bool | None = None,
) -> Draft:
    if operations is not None and raw is not None:
        raise ValidationError("Передайте либо operations, либо raw, но не оба сразу")

    if raw is not None:
        parsed_operations, errors = _parse_raw(raw)
        payload_repr: Any = {"raw": raw}
    else:
        parsed_operations, errors = normalize_operations(operations or [], ctx)
        payload_repr = {"operations": operations or []}

    payload_hash = hashlib.sha256(_canonical(payload_repr).encode("utf-8")).hexdigest()
    if idempotency_key is not None:
        existing = session.scalar(select(Draft).where(Draft.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.payload_hash == payload_hash:
                return existing
            audit.record_failure(
                ctx,
                actor=principal.actor,
                operation="draft.create",
                target=f"draft:{existing.id}",
                reason="Ключ идемпотентности уже использован с другим payload",
                details={"code": "IDEMPOTENCY_CONFLICT", "idempotency_key": idempotency_key},
            )
            raise IdempotencyConflict(
                "Ключ идемпотентности уже использован с другим payload",
                details={
                    "idempotency_key": idempotency_key,
                    "existing_draft_id": existing.id,
                },
            )

    if not parsed_operations and not errors:
        raise ValidationError("Черновик не содержит операций")

    resolved_base = base_version if base_version is not None else _derive_base_version(
        session,
        parsed_operations,
    )
    targets = _target_collections(session, parsed_operations)
    draft = Draft(
        status="invalid" if errors else "pending",
        operations=parsed_operations,
        raw_text=raw,
        errors=errors,
        base_version=resolved_base,
        collection_id=targets[0].id if len(targets) == 1 else None,
        idempotency_key=idempotency_key,
        payload_hash=payload_hash,
        note=note,
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
    )
    session.add(draft)
    session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="draft.create",
        target=f"draft:{draft.id}",
        details={
            "status": draft.status,
            "operations": len(parsed_operations),
            "base_version": resolved_base,
            "errors": [error["code"] for error in errors],
        },
    )
    session.commit()
    session.refresh(draft)

    if draft.status == "pending":
        auto_mode = settings_service.get_auto_mode(session, ctx) if auto is None else auto
        if auto_mode:
            _auto_apply(session, ctx, principal, draft)
            session.refresh(draft)
    return draft


def _auto_apply(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    draft: Draft,
) -> None:
    preview = build_preview(session, ctx, draft)
    if preview.classification != "additive" or not preview.diff or preview.errors:
        return
    try:
        apply_draft(session, ctx, principal, draft.id, confirm_destructive=False, auto=True)
    except CrmError:
        session.rollback()


def patch_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    note: str | None = None,
) -> Draft:
    draft = get_draft(session, draft_id)
    if draft.status not in {"pending", "invalid"}:
        raise DraftStateConflict(
            f"Черновик в статусе «{draft.status}» нельзя изменить",
            details={"draft_id": draft.id, "status": draft.status},
        )
    if operations is not None and raw is not None:
        raise ValidationError("Передайте либо operations, либо raw, но не оба сразу")
    if operations is not None or raw is not None:
        if raw is not None:
            parsed_operations, errors = _parse_raw(raw)
            draft.raw_text = raw
        else:
            parsed_operations, errors = normalize_operations(operations or [], ctx)
            draft.raw_text = None
        if not parsed_operations and not errors:
            raise ValidationError("Черновик не содержит операций")
        draft.operations = parsed_operations
        draft.errors = errors
        draft.status = "invalid" if errors else "pending"
        draft.payload_hash = hashlib.sha256(
            _canonical({"operations": parsed_operations}).encode("utf-8"),
        ).hexdigest()
        if draft.base_version is None:
            draft.base_version = _derive_base_version(session, parsed_operations)
        targets = _target_collections(session, parsed_operations)
        draft.collection_id = targets[0].id if len(targets) == 1 else None
    if note is not None:
        draft.note = note
    audit.record(
        session,
        actor=principal.actor,
        operation="draft.update",
        target=f"draft:{draft.id}",
        details={"status": draft.status, "operations": len(draft.operations or [])},
    )
    session.commit()
    session.refresh(draft)
    return draft


def reject_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    reason: str | None = None,
) -> Draft:
    draft = get_draft(session, draft_id)
    if draft.status == "applied":
        raise DraftStateConflict(
            "Применённый черновик нельзя отклонить",
            details={"draft_id": draft.id, "status": draft.status},
        )
    draft.status = "rejected"
    draft.rejected_at = utcnow()
    if reason:
        draft.note = reason
    audit.record(
        session,
        actor=principal.actor,
        operation="draft.reject",
        target=f"draft:{draft.id}",
        reason=reason,
    )
    session.commit()
    session.refresh(draft)
    return draft


def build_preview(session: Session, ctx: AppContext, draft: Draft) -> Preview:
    state = load_state(session)
    structural_errors = [dict(error) for error in (draft.errors or [])]
    errors = apply_operations(state, ctx, draft.operations or [])
    all_errors = [*structural_errors, *errors]
    diff = compute_diff(state)
    warnings = compute_warnings(session, ctx, state, diff)
    if all_errors:
        classification = "invalid"
    elif any(change["destructive"] for change in diff):
        classification = "destructive"
    else:
        classification = "additive"
    return Preview(
        classification=classification,
        diff=diff,
        warnings=warnings,
        errors=all_errors,
        state=state,
    )


def preview_draft(session: Session, ctx: AppContext, draft_id: int) -> tuple[Draft, dict[str, Any]]:
    draft = get_draft(session, draft_id)
    return draft, build_preview(session, ctx, draft).to_dict()


def apply_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    confirm_destructive: bool = False,
    auto: bool = False,
) -> tuple[Draft, dict[str, Any]]:
    draft = get_draft(session, draft_id)
    if draft.status == "applied":
        return draft, draft.result or {}
    if draft.status == "rejected":
        raise DraftStateConflict(
            "Отклонённый черновик нельзя применить",
            details={"draft_id": draft.id, "status": draft.status},
        )
    if draft.status == "invalid":
        raise ValidationError(
            "Черновик невалиден и не может быть применён",
            details={"draft_id": draft.id, "errors": draft.errors or []},
        )

    preview = build_preview(session, ctx, draft)
    if preview.errors:
        first = preview.errors[0]
        audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="draft.apply",
            target=f"draft:{draft.id}",
            reason=first["message"],
            details={"code": first["code"], "errors": preview.errors},
        )
        raise CrmError(first["message"], code=first["code"], details={"errors": preview.errors})

    if preview.classification == "destructive" and not confirm_destructive:
        audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="draft.apply",
            target=f"draft:{draft.id}",
            reason="Деструктивные изменения требуют подтверждения",
            details={"code": "CONFIRMATION_REQUIRED", "warnings": preview.warnings},
        )
        raise ConfirmationRequired(
            "Деструктивные изменения требуют подтверждения",
            details={"warnings": preview.warnings, "diff": preview.diff},
        )

    if draft.base_version is not None:
        touched = {
            change["collection"] for change in preview.diff if change.get("collection")
        }
        for slug in sorted(touched):
            sim = preview.state.collections.get(slug)
            if sim is None or sim.is_new or sim.deleted or sim.collection_id is None:
                continue
            current = session.scalar(
                select(Collection.schema_version).where(Collection.id == sim.collection_id),
            )
            if current is not None and current != draft.base_version:
                audit.record_failure(
                    ctx,
                    actor=principal.actor,
                    operation="draft.apply",
                    target=f"draft:{draft.id}",
                    reason="Версия схемы изменилась",
                    details={
                        "code": "VERSION_CONFLICT",
                        "collection": slug,
                        "base_version": draft.base_version,
                        "current_version": current,
                    },
                )
                raise VersionConflict(
                    f"Версия схемы «{slug}» изменилась",
                    details={
                        "collection": slug,
                        "base_version": draft.base_version,
                        "current_version": current,
                        "draft_id": draft.id,
                    },
                )

    try:
        result = _persist(session, ctx, draft, preview, principal, auto=auto)
    except VersionConflict as exc:
        session.rollback()
        audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="draft.apply",
            target=f"draft:{draft.id}",
            reason=exc.message,
            details={"code": exc.code, "details": exc.details},
        )
        raise
    draft.status = "applied"
    draft.applied_at = utcnow()
    draft.applied_version = result.get("schema_version")
    draft.result = result
    audit.record(
        session,
        actor=principal.actor,
        operation="draft.auto_apply" if auto else "draft.apply",
        target=f"draft:{draft.id}",
        details={
            "classification": preview.classification,
            "changes": len(preview.diff),
            "collections": result.get("collections", []),
            "auto_mode": auto,
        },
    )
    session.commit()
    session.refresh(draft)
    return draft, result


def _persist(
    session: Session,
    ctx: AppContext,
    draft: Draft,
    preview: Preview,
    principal: Principal,
    *,
    auto: bool,
) -> dict[str, Any]:
    state = preview.state
    now = utcnow()
    operation = "draft.auto_apply" if auto else "draft.apply"
    result: dict[str, Any] = {"collections": [], "changes": len(preview.diff)}
    changed = [
        sim
        for slug, sim in state.collections.items()
        if not sim.is_new
        and not sim.deleted
        and sim.collection_id is not None
        and state.original_collections[slug].signature() != sim.signature()
    ]

    for sim in changed:
        original = state.original_collections[sim.slug]
        base_version = original.schema_version
        updated = session.execute(
            update(Collection)
            .where(Collection.id == sim.collection_id, Collection.schema_version == base_version)
            .values(
                name=sim.name,
                description=sim.description,
                icon=sim.icon,
                view=sim.view,
                schema_version=base_version + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False),
        )
        if updated.rowcount != 1:
            current = session.scalar(
                select(Collection.schema_version).where(Collection.id == sim.collection_id),
            )
            raise VersionConflict(
                f"Версия схемы «{sim.slug}» изменилась",
                details={
                    "collection": sim.slug,
                    "base_version": base_version,
                    "current_version": current,
                    "draft_id": draft.id,
                },
            )
        sim.schema_version = base_version + 1

    deleted = [
        sim
        for sim in state.collections.values()
        if sim.deleted and not sim.is_new and sim.collection_id is not None
    ]
    deleted.extend(
        sim for sim in state.replaced if sim.collection_id is not None
    )
    for sim in deleted:
        collection = session.get(Collection, sim.collection_id)
        if collection is not None:
            session.delete(collection)
    if deleted:
        session.flush()

    for sim in state.collections.values():
        if not sim.is_new or sim.deleted:
            continue
        collection = Collection(
            slug=sim.slug,
            name=sim.name,
            description=sim.description,
            icon=sim.icon,
            view=sim.view,
            schema_version=1,
        )
        session.add(collection)
        session.flush()
        sim.collection_id = collection.id
        sim.schema_version = 1
        for index, item in enumerate(sorted(sim.fields, key=lambda entry: (entry.order, entry.key))):
            session.add(
                Field(
                    collection_id=collection.id,
                    key=item.key,
                    label=item.label,
                    type=item.type,
                    required=item.required,
                    config=item.config,
                    order=item.order if item.order is not None else index,
                ),
            )
        session.flush()
        versions_service.write_version(
            session,
            collection_id=collection.id,
            version=1,
            sim=sim,
            operation=operation,
            actor=principal.actor,
        )
        result["collections"].append({"slug": sim.slug, "schema_version": 1, "action": "created"})

    for sim in changed:
        _sync_fields(session, ctx, state, sim)
        versions_service.write_version(
            session,
            collection_id=sim.collection_id,
            version=sim.schema_version,
            sim=sim,
            operation=operation,
            actor=principal.actor,
        )
        result["collections"].append(
            {"slug": sim.slug, "schema_version": sim.schema_version, "action": "updated"},
        )
    for sim in deleted:
        result["collections"].append({"slug": sim.slug, "action": "deleted"})

    _sync_menu(session, state)
    _sync_permissions(session, state)
    session.flush()

    versions = [item["schema_version"] for item in result["collections"] if "schema_version" in item]
    result["schema_version"] = max(versions) if versions else None
    return result


def _sync_fields(session: Session, ctx: AppContext, state: SimState, sim: SimCollection) -> None:
    original = state.original_collections[sim.slug]
    rows = {
        row.key: row
        for row in session.scalars(
            select(Field).where(Field.collection_id == sim.collection_id),
        ).all()
    }
    current = {item.key: item for item in sim.fields}
    renamed_from = {item.renamed_from for item in sim.fields if item.renamed_from}
    for key in list(rows):
        if key not in current and key not in renamed_from:
            session.delete(rows.pop(key))

    for item in sim.fields:
        if not item.renamed_from:
            continue
        row = rows.pop(item.renamed_from, None)
        if row is None:
            continue
        old_key = row.key
        row.key = item.key
        rows[item.key] = row
        _move_record_key(session, sim.collection_id, old_key, item.key)
        item.field_id = row.id

    original_fields = {item.key: item for item in original.fields}
    for item in sim.fields:
        row = rows.pop(item.key, None)
        if row is None:
            session.add(
                Field(
                    collection_id=sim.collection_id,
                    key=item.key,
                    label=item.label,
                    type=item.type,
                    required=item.required,
                    config=item.config,
                    order=item.order,
                ),
            )
            continue
        previous = original_fields.get(item.renamed_from or item.key)
        old_type = previous.type if previous is not None else row.type
        if old_type != item.type:
            _migrate_field_values(
                session,
                ctx,
                sim.collection_id,
                item.key,
                old_type=old_type,
                new_type=item.type,
                config=item.config,
            )
        row.label = item.label
        row.type = item.type
        row.required = item.required
        row.config = item.config
        row.order = item.order

    for row in rows.values():
        session.delete(row)
    session.flush()


def _migrate_field_values(
    session: Session,
    ctx: AppContext,
    collection_id: int,
    key: str,
    *,
    old_type: str,
    new_type: str,
    config: dict[str, Any],
) -> int:
    handler = ctx.registry.resolve_migration(old_type, new_type)
    changed = 0
    for record in session.scalars(
        select(Record).where(Record.collection_id == collection_id),
    ).all():
        data = dict(record.data or {})
        if key not in data:
            continue
        value = data[key]
        if value in (None, ""):
            continue
        new_value: Any = None
        if handler is not None:
            try:
                migrated = ctx.registry.migrate_value(handler, value, config)
                if migrated is not None:
                    new_value = ctx.registry.validate_value(new_type, migrated, config)
            except CrmError:
                new_value = None
        data[key] = new_value
        record.data = data
        changed += 1
    session.flush()
    return changed


def _move_record_key(session: Session, collection_id: int, old_key: str, new_key: str) -> None:
    for record in session.scalars(
        select(Record).where(Record.collection_id == collection_id),
    ).all():
        data = dict(record.data or {})
        if old_key not in data:
            continue
        data[new_key] = data.pop(old_key)
        record.data = data


def _sync_menu(session: Session, state: SimState) -> None:
    rows = list(session.scalars(select(MenuItem)).all())
    by_id = {row.id: row for row in rows}
    by_label = {row.label: row for row in rows}
    active = {label: item for label, item in state.menu.items() if not item.deleted}

    for row in rows:
        sim = state.menu.get(row.label)
        keep = sim is not None and not sim.deleted
        if not keep:
            keep = any(item.menu_id == row.id for item in active.values())
        if not keep:
            session.delete(row)
    session.flush()

    slugs = {item.collection_slug for item in active.values() if item.collection_slug}
    collection_ids: dict[str, int] = {}
    if slugs:
        for collection in session.scalars(
            select(Collection).where(Collection.slug.in_(sorted(slugs))),
        ).all():
            collection_ids[collection.slug] = collection.id

    written: dict[str, MenuItem] = {}
    for label, item in sorted(active.items(), key=lambda pair: pair[1].order):
        row = by_id.get(item.menu_id) if item.menu_id else by_label.get(label)
        if row is None or row in session.deleted:
            row = MenuItem(label=label)
            session.add(row)
        row.label = label
        row.icon = item.icon
        row.order = item.order
        row.collection_id = collection_ids.get(item.collection_slug) if item.collection_slug else None
        written[label] = row
    session.flush()

    for label, item in active.items():
        row = written[label]
        parent = written.get(item.parent) if item.parent else None
        row.parent_id = parent.id if parent is not None else None
    session.flush()


def _sync_permissions(session: Session, state: SimState) -> None:
    id_to_slug = {
        collection.id: collection.slug
        for collection in session.scalars(select(Collection)).all()
    }
    rows = list(session.scalars(select(CollectionPermission)).all())
    by_key = {(row.user_id, id_to_slug.get(row.collection_id)): row for row in rows}
    active = {
        key: value for key, value in state.permissions.items() if not value.deleted
    }
    for key, row in by_key.items():
        if key not in active:
            session.delete(row)
    session.flush()
    for key, item in active.items():
        row = by_key.get(key)
        if row is None:
            collection_id = next(
                (collection_id for collection_id, slug in id_to_slug.items() if slug == item.collection_slug),
                None,
            )
            if collection_id is None:
                continue
            row = CollectionPermission(
                user_id=item.user_id,
                collection_id=collection_id,
                can_read=item.can_read,
                can_write=item.can_write,
            )
            session.add(row)
        else:
            row.can_read = item.can_read
            row.can_write = item.can_write
    session.flush()


def create_rollback_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    version: int,
) -> Draft:
    draft = versions_service.create_rollback_draft(session, ctx, principal, collection, version)
    audit.record(
        session,
        actor=principal.actor,
        operation="collection.rollback_draft",
        target=f"collection:{collection.slug}",
        details={"version": version, "draft_id": draft.id},
    )
    session.commit()
    return draft
