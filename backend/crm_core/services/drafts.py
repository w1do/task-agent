from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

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
from ..models import (
    Collection,
    CollectionPermission,
    CollectionVersion,
    DataSnapshot,
    Draft,
    Field,
    MenuItem,
    Record,
    utcnow,
)
from ..security import Principal
from . import audit, record_indexes
from . import migrations as migrations_service
from . import settings as settings_service
from . import versions as versions_service
from . import views as views_service
from .schema_sim import (
    SimCollection,
    SimField,
    SimState,
    apply_operations,
    compute_diff,
    compute_warnings,
    load_state,
    normalize_operations,
    original_for_sim,
    original_for_slug,
    try_migrate_value,
)

COLLECTION_TARGET_OPS = {
    "update_collection",
    "rename_collection",
    "delete_collection",
    "add_field",
    "update_field",
    "rename_field",
    "remove_field",
    "set_view",
    "set_permission",
}

DESTRUCTIVE_SNAPSHOT_KINDS = {"field.remove", "field.type_change", "collection.delete"}


@dataclass
class Preview:
    classification: str
    diff: list[dict[str, Any]]
    warnings: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    state: SimState
    indexes: list[dict[str, Any]]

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
            "indexes": self.indexes,
            "proposed": proposed,
        }


@dataclass
class SnapshotPayload:
    collection_id: int | None
    collection_version_id: int | None
    collection_slug: str
    version: int
    operation: str | None
    records: list[dict[str, Any]]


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


async def _target_collections(session: AsyncSession, operations: list[dict[str, Any]]) -> list[Collection]:
    slugs = {
        operation.get("slug")
        for operation in operations
        if operation.get("op") in COLLECTION_TARGET_OPS and operation.get("slug")
    }
    if not slugs:
        return []
    return list((await session.scalars(select(Collection).where(Collection.slug.in_(sorted(slugs))))).all())


async def _derive_base_versions(
    session: AsyncSession,
    operations: list[dict[str, Any]],
) -> tuple[int | None, dict[str, int] | None]:
    targets = await _target_collections(session, operations)
    if not targets:
        return None, None
    versions = {collection.slug: collection.schema_version for collection in targets}
    resolved = targets[0].schema_version if len(targets) == 1 else None
    return resolved, versions


def serialize_draft(draft: Draft) -> dict[str, Any]:
    return {
        "id": draft.id,
        "status": draft.status,
        "operations": draft.operations or [],
        "raw_text": draft.raw_text,
        "base_version": draft.base_version,
        "base_versions": draft.base_versions,
        "rollback_version": draft.rollback_version,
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


async def get_draft(session: AsyncSession, draft_id: int) -> Draft:
    draft = await session.get(Draft, draft_id)
    if draft is None:
        raise NotFound(f"Черновик {draft_id} не найден", details={"draft_id": draft_id})
    return draft


async def list_drafts(
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Draft]:
    statement = select(Draft)
    if status:
        statement = statement.where(Draft.status == status)
    statement = statement.order_by(Draft.id.desc()).limit(min(limit, 200)).offset(max(offset, 0))
    return list((await session.scalars(statement)).all())


async def count_drafts(session: AsyncSession, *, status: str | None = None) -> int:
    statement = select(func.count()).select_from(Draft)
    if status:
        statement = statement.where(Draft.status == status)
    return int(await session.scalar(statement) or 0)


async def create_draft(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    base_version: int | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
    auto: bool | None = None,
    rollback_version: int | None = None,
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
        existing = await session.scalar(select(Draft).where(Draft.idempotency_key == idempotency_key))
        if existing is not None:
            return await _resolve_idempotency(
                session,
                ctx,
                principal,
                existing,
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
            )

    if not parsed_operations and not errors:
        raise ValidationError("Черновик не содержит операций")

    derived_base, derived_versions = await _derive_base_versions(session, parsed_operations)
    resolved_base: int | None
    base_versions: dict[str, int] | None
    if base_version is not None:
        resolved_base = base_version
        base_versions = (
            {slug: base_version for slug in derived_versions}
            if derived_versions is not None
            else None
        )
    else:
        resolved_base = derived_base
        base_versions = derived_versions
    targets = await _target_collections(session, parsed_operations)
    draft = Draft(
        status="invalid" if errors else "pending",
        operations=parsed_operations,
        raw_text=raw,
        errors=errors,
        base_version=resolved_base,
        base_versions=base_versions,
        rollback_version=rollback_version,
        collection_id=targets[0].id if len(targets) == 1 else None,
        idempotency_key=idempotency_key,
        payload_hash=payload_hash,
        note=note,
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
    )
    session.add(draft)
    try:
        await session.flush()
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
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if idempotency_key is None:
            raise
        existing = await session.scalar(
            select(Draft).where(Draft.idempotency_key == idempotency_key),
        )
        if existing is None:
            raise
        return await _resolve_idempotency(
            session,
            ctx,
            principal,
            existing,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
        )
    await session.refresh(draft)

    if draft.status == "pending":
        auto_mode = await settings_service.get_auto_mode(session, ctx) if auto is None else auto
        if auto_mode:
            await _auto_apply(session, ctx, principal, draft)
            await session.refresh(draft)
    return draft


async def _resolve_idempotency(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    existing: Draft,
    *,
    idempotency_key: str,
    payload_hash: str,
) -> Draft:
    if existing.payload_hash == payload_hash:
        return existing
    await audit.record_failure(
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


async def _auto_apply(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    draft: Draft,
) -> None:
    preview = await build_preview(session, ctx, draft)
    if preview.classification != "additive" or not preview.diff or preview.errors:
        return
    try:
        await apply_draft(session, ctx, principal, draft.id, confirm_destructive=False, auto=True)
    except CrmError:
        await session.rollback()


async def patch_draft(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    note: str | None = None,
) -> Draft:
    draft = await get_draft(session, draft_id)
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
        derived_base, derived_versions = await _derive_base_versions(session, parsed_operations)
        if draft.base_version is None:
            draft.base_version = derived_base
        if draft.base_versions is None:
            draft.base_versions = derived_versions
        elif derived_versions is not None:
            merged_versions = dict(draft.base_versions)
            for slug, version in derived_versions.items():
                merged_versions.setdefault(slug, version)
            draft.base_versions = merged_versions
        targets = await _target_collections(session, parsed_operations)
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
    await session.commit()
    await session.refresh(draft)
    return draft


async def reject_draft(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    reason: str | None = None,
) -> Draft:
    draft = await get_draft(session, draft_id)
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
    await session.commit()
    await session.refresh(draft)
    return draft


async def build_preview(session: AsyncSession, ctx: AppContext, draft: Draft) -> Preview:
    state = await load_state(session)
    structural_errors = [dict(error) for error in (draft.errors or [])]
    errors = apply_operations(state, ctx, draft.operations or [])
    all_errors = [*structural_errors, *errors]
    diff = compute_diff(state)
    warnings = await compute_warnings(session, ctx, state, diff, draft)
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
        indexes=_preview_index_changes(state, ctx),
    )


def _preview_index_changes(state: SimState, ctx: AppContext) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for slug, sim in state.collections.items():
        if sim.is_new and not sim.deleted:
            for field in sim.fields:
                if record_indexes.is_indexed(field.config):
                    changes.append({"collection": slug, "field": field.key, "action": "create"})
            continue
        original = original_for_sim(state, sim)
        if sim.deleted:
            fields = original.fields if original is not None else sim.fields
            for field in fields:
                if record_indexes.is_indexed(field.config):
                    changes.append({"collection": slug, "field": field.key, "action": "drop"})
            continue
        if original is None:
            continue
        old_fields = {field.key: field for field in original.fields}
        new_keys = {field.key for field in sim.fields}
        for field in sim.fields:
            previous = old_fields.get(field.renamed_from or field.key)
            was_indexed = previous is not None and record_indexes.is_indexed(previous.config)
            is_indexed = record_indexes.is_indexed(field.config)
            if is_indexed and not was_indexed:
                changes.append({"collection": slug, "field": field.key, "action": "create"})
            elif was_indexed and not is_indexed:
                changes.append({"collection": slug, "field": field.key, "action": "drop"})
            elif was_indexed and previous is not None:
                renamed = previous.key != field.key
                type_changed = record_indexes.is_numeric_field(
                    ctx.registry, previous.type
                ) != record_indexes.is_numeric_field(ctx.registry, field.type)
                if renamed or type_changed:
                    changes.append({"collection": slug, "field": field.key, "action": "recreate"})
        for key, previous in old_fields.items():
            if key in new_keys:
                continue
            if any(field.renamed_from == key for field in sim.fields):
                continue
            if record_indexes.is_indexed(previous.config):
                changes.append({"collection": slug, "field": key, "action": "drop"})
    for sim in state.replaced:
        for field in sim.fields:
            if record_indexes.is_indexed(field.config):
                changes.append({"collection": sim.slug, "field": field.key, "action": "drop"})
    return changes


async def preview_draft(
    session: AsyncSession,
    ctx: AppContext,
    draft_id: int,
) -> tuple[Draft, dict[str, Any]]:
    draft = await get_draft(session, draft_id)
    return draft, (await build_preview(session, ctx, draft)).to_dict()


async def apply_draft(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    draft_id: int,
    *,
    confirm_destructive: bool = False,
    auto: bool = False,
) -> tuple[Draft, dict[str, Any]]:
    draft = await get_draft(session, draft_id)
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

    preview = await build_preview(session, ctx, draft)
    if preview.errors:
        first = preview.errors[0]
        await audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="draft.apply",
            target=f"draft:{draft.id}",
            reason=first["message"],
            details={"code": first["code"], "errors": preview.errors},
        )
        raise CrmError(first["message"], code=first["code"], details={"errors": preview.errors})

    if preview.classification == "destructive" and not confirm_destructive:
        message = "Деструктивные изменения требуют подтверждения"
        details: dict[str, Any] = {"warnings": preview.warnings, "diff": preview.diff}
        non_convertible_warnings = [
            warning
            for warning in preview.warnings
            if warning.get("code") == "FIELD_TYPE_CHANGE"
            and int(warning.get("non_convertible_count") or 0) > 0
        ]
        if non_convertible_warnings:
            non_convertible_total = sum(
                int(warning.get("non_convertible_count") or 0)
                for warning in non_convertible_warnings
            )
            sample_ids: list[int] = []
            for warning in non_convertible_warnings:
                for record_id in warning.get("non_convertible_ids") or []:
                    if isinstance(record_id, int) and record_id not in sample_ids:
                        sample_ids.append(record_id)
            sample_ids = sample_ids[:5]
            details["non_convertible"] = {
                "count": non_convertible_total,
                "record_ids": sample_ids,
            }
            message = (
                f"{message}; не конвертируются значения: {non_convertible_total} "
                f"(записи: {', '.join(str(record_id) for record_id in sample_ids)})"
            )
        await audit.record_failure(
            ctx,
            actor=principal.actor,
            operation="draft.apply",
            target=f"draft:{draft.id}",
            reason=message,
            details={"code": "CONFIRMATION_REQUIRED", "warnings": preview.warnings},
        )
        raise ConfirmationRequired(
            message,
            details=details,
        )

    base_versions = draft.base_versions or {}
    touched = sorted(
        {str(change["collection"]) for change in preview.diff if change.get("collection")},
    )
    for slug in touched:
        sim = preview.state.collections.get(slug)
        if sim is None or sim.is_new or sim.collection_id is None:
            continue
        baseline = base_versions.get(slug)
        if baseline is None and sim.renamed_from is not None:
            baseline = base_versions.get(sim.renamed_from)
        if baseline is None:
            baseline = draft.base_version
        if baseline is None:
            continue
        current = await session.scalar(
            select(Collection.schema_version).where(Collection.id == sim.collection_id),
        )
        if current is not None and current != baseline:
            await audit.record_failure(
                ctx,
                actor=principal.actor,
                operation="draft.apply",
                target=f"draft:{draft.id}",
                reason="Версия схемы изменилась",
                details={
                    "code": "VERSION_CONFLICT",
                    "collection": slug,
                    "base_version": baseline,
                    "current_version": current,
                },
            )
            raise VersionConflict(
                f"Версия схемы «{slug}» изменилась",
                details={
                    "collection": slug,
                    "base_version": baseline,
                    "current_version": current,
                    "draft_id": draft.id,
                },
            )

    draft_id = draft.id
    snapshot_payloads = await _build_snapshot_payloads(session, preview)
    try:
        for payload in snapshot_payloads:
            session.add(_snapshot_row(payload, draft_id, principal))
        await session.flush()
        result = await _persist(
            session,
            ctx,
            draft,
            preview,
            principal,
            auto=auto,
            confirm_destructive=confirm_destructive,
        )
    except Exception as exc:
        await session.rollback()
        await _preserve_failed_snapshots(ctx, snapshot_payloads, draft_id, principal)
        if isinstance(exc, CrmError):
            await audit.record_failure(
                ctx,
                actor=principal.actor,
                operation="draft.apply",
                target=f"draft:{draft_id}",
                reason=exc.message,
                details={"code": exc.code, "details": exc.details},
            )
        else:
            await audit.record_failure(
                ctx,
                actor=principal.actor,
                operation="draft.apply",
                target=f"draft:{draft_id}",
                reason=str(exc),
                details={"code": "INTERNAL_ERROR"},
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
    await session.commit()
    await session.refresh(draft)
    migration_ids = [
        int(item["id"])
        for item in result.get("migrations", [])
        if isinstance(item, dict) and isinstance(item.get("id"), int)
    ]
    if migration_ids and ctx.settings.migration_worker_enabled:
        migrations_service.enqueue_jobs(ctx, migration_ids)
    return draft, result


async def _build_snapshot_payloads(session: AsyncSession, preview: Preview) -> list[SnapshotPayload]:
    targets: dict[str, tuple[int, int]] = {}
    operations: dict[str, set[str]] = {}
    for change in preview.diff:
        if not change.get("destructive"):
            continue
        kind = change.get("kind")
        if kind not in DESTRUCTIVE_SNAPSHOT_KINDS:
            continue
        slug = change.get("collection")
        if not isinstance(slug, str):
            continue
        original = original_for_slug(preview.state, slug)
        if original is None or original.is_new or original.collection_id is None:
            continue
        targets[slug] = (original.collection_id, original.schema_version)
        operations.setdefault(slug, set()).add(str(kind))
    payloads: list[SnapshotPayload] = []
    for slug in sorted(targets):
        collection_id, version = targets[slug]
        version_id = await session.scalar(
            select(CollectionVersion.id).where(
                CollectionVersion.collection_id == collection_id,
                CollectionVersion.version == version,
            ),
        )
        records = [
            {
                "id": record.id,
                "data": copy.deepcopy(record.data or {}),
                "created_by": record.created_by,
                "created_at": _iso(record.created_at),
                "updated_at": _iso(record.updated_at),
            }
            for record in (await session.scalars(
                select(Record)
                .where(Record.collection_id == collection_id)
                .order_by(Record.id),
            )).all()
        ]
        payloads.append(
            SnapshotPayload(
                collection_id=collection_id,
                collection_version_id=version_id,
                collection_slug=slug,
                version=version,
                operation=",".join(sorted(operations[slug])),
                records=records,
            ),
        )
    return payloads


def _snapshot_row(payload: SnapshotPayload, draft_id: int, principal: Principal) -> DataSnapshot:
    return DataSnapshot(
        collection_id=payload.collection_id,
        collection_version_id=payload.collection_version_id,
        collection_slug=payload.collection_slug,
        version=payload.version,
        draft_id=draft_id,
        operation=payload.operation,
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
        records=payload.records,
    )


async def _preserve_failed_snapshots(
    ctx: AppContext,
    payloads: list[SnapshotPayload],
    draft_id: int,
    principal: Principal,
) -> None:
    if not payloads:
        return
    async with ctx.session_factory() as session:
        for payload in payloads:
            session.add(_snapshot_row(payload, draft_id, principal))
        await session.commit()


async def _persist(
    session: AsyncSession,
    ctx: AppContext,
    draft: Draft,
    preview: Preview,
    principal: Principal,
    *,
    auto: bool,
    confirm_destructive: bool,
) -> dict[str, Any]:
    state = preview.state
    now = utcnow()
    operation = "draft.auto_apply" if auto else "draft.apply"
    result: dict[str, Any] = {"collections": [], "changes": len(preview.diff)}
    changed: list[SimCollection] = []
    for sim in state.collections.values():
        if sim.is_new or sim.deleted or sim.collection_id is None:
            continue
        original_sim = original_for_sim(state, sim)
        if original_sim is None:
            continue
        if original_sim.signature() != sim.signature():
            changed.append(sim)

    for sim in changed:
        original = original_for_sim(state, sim)
        if original is None:
            continue
        base_version = original.schema_version
        updated = await session.execute(
            update(Collection)
            .where(Collection.id == sim.collection_id, Collection.schema_version == base_version)
            .values(
                slug=sim.slug,
                name=sim.name,
                description=sim.description,
                icon=sim.icon,
                view=sim.view,
                schema_version=base_version + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False),
        )
        if cast(CursorResult[Any], updated).rowcount != 1:
            current = await session.scalar(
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
        collection = await session.get(Collection, sim.collection_id)
        if collection is not None:
            original_deleted = original_for_sim(state, sim)
            fields = original_deleted.fields if original_deleted is not None else sim.fields
            await record_indexes.drop_collection_indexes(
                session,
                cast(int, sim.collection_id),
                fields,
                ctx.registry,
            )
            await views_service.delete_collection_views(session, cast(int, sim.collection_id))
            await session.delete(collection)
    if deleted:
        await session.flush()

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
        await session.flush()
        sim.collection_id = collection.id
        sim.schema_version = 1
        field_rows: list[tuple[Any, Field]] = []
        for index, item in enumerate(sorted(sim.fields, key=lambda entry: (entry.order, entry.key))):
            field_row = Field(
                collection_id=collection.id,
                key=item.key,
                label=item.label,
                type=item.type,
                required=item.required,
                config=item.config,
                order=item.order if item.order is not None else index,
            )
            session.add(field_row)
            field_rows.append((item, field_row))
        await session.flush()
        for item, field_row in field_rows:
            item.field_id = field_row.id
        await record_indexes.sync_collection_indexes(
            session,
            collection.id,
            [],
            sim.fields,
            ctx.registry,
        )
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
        original_changed = original_for_sim(state, sim)
        record_operations = _planned_record_operations(original_changed, sim)
        record_count = await _collection_record_count(session, sim.collection_id)
        background = (
            bool(record_operations)
            and record_count > ctx.settings.migration_inline_limit
        )
        field_events = await _sync_fields(
            session,
            ctx,
            state,
            sim,
            draft_id=draft.id,
            confirm_destructive=confirm_destructive,
            defer_records=background,
        )
        await views_service.reconcile_collection_views(
            session,
            ctx,
            cast(int, sim.collection_id),
            sim.fields,
        )
        for event in field_events:
            audit.record(
                session,
                actor=principal.actor,
                operation=event["operation"],
                target=event["target"],
                details=event["details"],
            )
        restored = await _restore_snapshot_records(session, draft, sim, principal)
        if restored is not None:
            result["rollback"] = restored
        if background:
            job = await migrations_service.create_job(
                session,
                collection_id=cast(int, sim.collection_id),
                collection_slug=sim.slug,
                operations=record_operations,
                old_index_fields=_index_fields_payload(
                    original_changed.fields if original_changed is not None else [],
                ),
                new_index_fields=_index_fields_payload(sim.fields),
                schema_version=sim.schema_version,
                total=record_count,
                batch_size=ctx.settings.migration_batch_size,
                principal=principal,
            )
            result.setdefault("migrations", []).append(
                {"id": job.id, "collection": sim.slug, "status": job.status},
            )
        else:
            await _set_records_schema_version(
                session,
                cast(int, sim.collection_id),
                sim.schema_version,
            )
            await record_indexes.sync_collection_indexes(
                session,
                cast(int, sim.collection_id),
                original_changed.fields if original_changed is not None else [],
                sim.fields,
                ctx.registry,
            )
        versions_service.write_version(
            session,
            collection_id=cast(int, sim.collection_id),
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

    await _sync_menu(session, state)
    await _sync_permissions(session, state)
    await session.flush()

    versions = [item["schema_version"] for item in result["collections"] if "schema_version" in item]
    result["schema_version"] = max(versions) if versions else None
    return result


def _planned_record_operations(
    original: SimCollection | None,
    sim: SimCollection,
) -> list[dict[str, Any]]:
    if original is None:
        return []
    old_fields = {field.key: field for field in original.fields}
    new_fields = {field.key: field for field in sim.fields}
    operations: list[dict[str, Any]] = []
    renamed_old: set[str] = set()
    for field in sim.fields:
        if not field.renamed_from:
            continue
        if field.renamed_from not in old_fields:
            continue
        operations.append(
            {"kind": "rename", "from": field.renamed_from, "to": field.key},
        )
        renamed_old.add(field.renamed_from)
    for field in sim.fields:
        previous = old_fields.get(field.renamed_from or field.key)
        if previous is None or previous.type == field.type:
            continue
        operations.append(
            {
                "kind": "type_change",
                "key": field.key,
                "old_type": previous.type,
                "new_type": field.type,
                "config": dict(field.config or {}),
            },
        )
    for previous in original.fields:
        if previous.key in new_fields or previous.key in renamed_old:
            continue
        operations.append({"kind": "remove", "key": previous.key})
    return operations


def _index_fields_payload(fields: list[SimField]) -> list[dict[str, Any]]:
    return [
        {"key": field.key, "type": field.type, "config": {"indexed": True}}
        for field in fields
        if record_indexes.is_indexed(field.config)
    ]


async def _collection_record_count(session: AsyncSession, collection_id: int | None) -> int:
    if collection_id is None:
        return 0
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Record)
            .where(Record.collection_id == collection_id),
        )
        or 0,
    )


async def _sync_fields(
    session: AsyncSession,
    ctx: AppContext,
    state: SimState,
    sim: SimCollection,
    *,
    draft_id: int,
    confirm_destructive: bool,
    defer_records: bool = False,
) -> list[dict[str, Any]]:
    original = original_for_sim(state, sim)
    if original is None:
        return []
    rows = {
        row.key: row
        for row in (await session.scalars(
            select(Field).where(Field.collection_id == sim.collection_id),
        )).all()
    }
    current = {item.key: item for item in sim.fields}
    renamed_from = {item.renamed_from for item in sim.fields if item.renamed_from}
    events: list[dict[str, Any]] = []
    for key in list(rows):
        if key not in current and key not in renamed_from:
            await session.delete(rows.pop(key))
            removed = (
                {"records_affected": 0, "records_with_values": 0}
                if defer_records
                else await _remove_record_key(session, cast(int, sim.collection_id), key)
            )
            events.append(
                {
                    "operation": "field.remove",
                    "target": f"collection:{sim.slug}:field:{key}",
                    "details": {
                        "collection": sim.slug,
                        "field": key,
                        "records_affected": removed["records_affected"],
                        "records_with_values": removed["records_with_values"],
                        "background": defer_records,
                        "draft_id": draft_id,
                    },
                },
            )

    for item in sim.fields:
        if not item.renamed_from:
            continue
        row = rows.pop(item.renamed_from, None)
        if row is None:
            continue
        old_key = row.key
        row.key = item.key
        rows[item.key] = row
        if not defer_records:
            await _move_record_key(session, cast(int, sim.collection_id), old_key, item.key)
        item.field_id = row.id

    original_fields = {item.key: item for item in original.fields}
    for item in sim.fields:
        row = rows.pop(item.key, None)
        if row is None:
            new_field = Field(
                collection_id=sim.collection_id,
                key=item.key,
                label=item.label,
                type=item.type,
                required=item.required,
                config=item.config,
                order=item.order,
            )
            session.add(new_field)
            await session.flush()
            item.field_id = new_field.id
            continue
        previous = original_fields.get(item.renamed_from or item.key)
        old_type = previous.type if previous is not None else row.type
        if old_type != item.type:
            if defer_records:
                migration = {
                    "records_affected": 0,
                    "migrated": 0,
                    "values_reset": 0,
                    "non_convertible_count": 0,
                    "non_convertible_ids": [],
                    "migration_available": (
                        ctx.registry.resolve_value_migration(old_type, item.type) is not None
                    ),
                    "background": True,
                }
            else:
                migration = await _migrate_field_values(
                    session,
                    ctx,
                    cast(int, sim.collection_id),
                    item.key,
                    old_type=old_type,
                    new_type=item.type,
                    config=item.config,
                    confirm_destructive=confirm_destructive,
                )
            events.append(
                {
                    "operation": "field.type_change",
                    "target": f"collection:{sim.slug}:field:{item.key}",
                    "details": {
                        "collection": sim.slug,
                        "field": item.key,
                        "from": old_type,
                        "to": item.type,
                        **migration,
                        "draft_id": draft_id,
                    },
                },
            )
        row.label = item.label
        row.type = item.type
        row.required = item.required
        row.config = item.config
        row.order = item.order
        item.field_id = row.id

    for row in rows.values():
        removed = (
            {"records_affected": 0, "records_with_values": 0}
            if defer_records
            else await _remove_record_key(session, cast(int, sim.collection_id), row.key)
        )
        await session.delete(row)
        events.append(
            {
                "operation": "field.remove",
                "target": f"collection:{sim.slug}:field:{row.key}",
                "details": {
                    "collection": sim.slug,
                    "field": row.key,
                    "records_affected": removed["records_affected"],
                    "records_with_values": removed["records_with_values"],
                    "background": defer_records,
                    "draft_id": draft_id,
                },
            },
        )
    await session.flush()
    return events


async def _migrate_field_values(
    session: AsyncSession,
    ctx: AppContext,
    collection_id: int,
    key: str,
    *,
    old_type: str,
    new_type: str,
    config: dict[str, Any],
    confirm_destructive: bool,
) -> dict[str, Any]:
    handler = ctx.registry.resolve_value_migration(old_type, new_type)
    records = list(
        (await session.scalars(
            select(Record).where(Record.collection_id == collection_id).order_by(Record.id),
        )).all(),
    )
    converted: dict[int, Any] = {}
    non_convertible: list[int] = []
    records_affected = 0
    for record in records:
        values = dict(record.data or {})
        if key not in values:
            continue
        value = values[key]
        if value in (None, ""):
            continue
        records_affected += 1
        converted_ok, migrated = try_migrate_value(
            ctx,
            handler,
            new_type,
            value,
            config,
        )
        if converted_ok:
            converted[record.id] = migrated
        else:
            non_convertible.append(record.id)
    sample_ids = non_convertible[:5]
    if non_convertible and not confirm_destructive:
        raise ValidationError(
            f"Не удалось сконвертировать значения поля «{key}» из «{old_type}» в "
            f"«{new_type}»: {len(non_convertible)} записей "
            f"(записи: {', '.join(str(record_id) for record_id in sample_ids)})",
            details={
                "collection_id": collection_id,
                "field": key,
                "from": old_type,
                "to": new_type,
                "non_convertible_count": len(non_convertible),
                "non_convertible_ids": sample_ids,
            },
        )
    now = utcnow()
    for record in records:
        values = dict(record.data or {})
        if key not in values:
            continue
        value = values[key]
        if value in (None, ""):
            continue
        values[key] = converted.get(record.id)
        record.data = values
        record.updated_at = now
    await session.flush()
    return {
        "records_affected": records_affected,
        "migrated": len(converted),
        "values_reset": len(non_convertible),
        "non_convertible_count": len(non_convertible),
        "non_convertible_ids": sample_ids,
        "migration_available": handler is not None,
    }


async def _remove_record_key(
    session: AsyncSession,
    collection_id: int,
    key: str,
) -> dict[str, int]:
    affected = 0
    with_values = 0
    now = utcnow()
    for record in (await session.scalars(
        select(Record).where(Record.collection_id == collection_id),
    )).all():
        values = dict(record.data or {})
        if key not in values:
            continue
        affected += 1
        if values.get(key) not in (None, "", [], {}):
            with_values += 1
        values.pop(key)
        record.data = values
        record.updated_at = now
    await session.flush()
    return {"records_affected": affected, "records_with_values": with_values}


async def _set_records_schema_version(
    session: AsyncSession,
    collection_id: int,
    schema_version: int,
) -> None:
    await session.execute(
        update(Record)
        .where(
            Record.collection_id == collection_id,
            Record.schema_version != schema_version,
        )
        .values(schema_version=schema_version),
    )


async def _restore_snapshot_records(
    session: AsyncSession,
    draft: Draft,
    sim: SimCollection,
    principal: Principal,
) -> dict[str, Any] | None:
    if draft.rollback_version is None or sim.collection_id is None:
        return None
    snapshot = await session.scalar(
        select(DataSnapshot)
        .where(
            DataSnapshot.collection_id == sim.collection_id,
            DataSnapshot.version == draft.rollback_version,
        )
        .order_by(DataSnapshot.id.desc()),
    )
    if snapshot is None:
        return None
    saved: dict[int, dict[str, Any]] = {}
    for entry in snapshot.records or []:
        entry_id = entry.get("id")
        entry_data = entry.get("data")
        if isinstance(entry_id, int) and isinstance(entry_data, dict):
            saved[entry_id] = entry_data
    now = utcnow()
    restored = 0
    for record in (await session.scalars(
        select(Record).where(Record.collection_id == sim.collection_id),
    )).all():
        if record.id not in saved:
            continue
        record.data = copy.deepcopy(saved[record.id])
        record.updated_at = now
        restored += 1
    audit.record(
        session,
        actor=principal.actor,
        operation="collection.rollback_data",
        target=f"collection:{sim.slug}",
        details={
            "version": draft.rollback_version,
            "snapshot_id": snapshot.id,
            "restored_records": restored,
        },
    )
    await session.flush()
    return {
        "collection": sim.slug,
        "version": draft.rollback_version,
        "snapshot_id": snapshot.id,
        "restored_records": restored,
    }


async def _move_record_key(session: AsyncSession, collection_id: int, old_key: str, new_key: str) -> None:
    now = utcnow()
    for record in (await session.scalars(
        select(Record).where(Record.collection_id == collection_id),
    )).all():
        values = dict(record.data or {})
        if old_key not in values:
            continue
        values[new_key] = values.pop(old_key)
        record.data = values
        record.updated_at = now


async def _sync_menu(session: AsyncSession, state: SimState) -> None:
    rows = list((await session.scalars(select(MenuItem))).all())
    by_id = {row.id: row for row in rows}
    by_label = {row.label: row for row in rows}
    active = {label: item for label, item in state.menu.items() if not item.deleted}

    for row in rows:
        sim = state.menu.get(row.label)
        keep = sim is not None and not sim.deleted
        if not keep:
            keep = any(item.menu_id == row.id for item in active.values())
        if not keep:
            await session.delete(row)
    await session.flush()

    slugs = {item.collection_slug for item in active.values() if item.collection_slug}
    collection_ids: dict[str, int] = {}
    if slugs:
        for collection in (await session.scalars(
            select(Collection).where(Collection.slug.in_(sorted(slugs))),
        )).all():
            collection_ids[collection.slug] = collection.id

    written: dict[str, MenuItem] = {}
    for label, item in sorted(active.items(), key=lambda pair: pair[1].order):
        menu_row = by_id.get(item.menu_id) if item.menu_id else by_label.get(label)
        if menu_row is None or menu_row in session.deleted:
            menu_row = MenuItem(label=label)
            session.add(menu_row)
        menu_row.label = label
        menu_row.icon = item.icon
        menu_row.order = item.order
        menu_row.collection_id = (
            collection_ids.get(item.collection_slug) if item.collection_slug else None
        )
        written[label] = menu_row
    await session.flush()

    for label, item in active.items():
        row = written[label]
        parent = written.get(item.parent) if item.parent else None
        row.parent_id = parent.id if parent is not None else None
    await session.flush()


async def _sync_permissions(session: AsyncSession, state: SimState) -> None:
    id_to_slug = {
        collection.id: collection.slug
        for collection in (await session.scalars(select(Collection))).all()
    }
    rows = list((await session.scalars(select(CollectionPermission))).all())
    by_key = {(row.user_id, id_to_slug.get(row.collection_id)): row for row in rows}
    active = {
        key: value for key, value in state.permissions.items() if not value.deleted
    }
    for key, row in by_key.items():
        if key not in active:
            await session.delete(row)
    await session.flush()
    for key, item in active.items():
        permission_row = by_key.get(key)
        if permission_row is None:
            collection_id = next(
                (collection_id for collection_id, slug in id_to_slug.items() if slug == item.collection_slug),
                None,
            )
            if collection_id is None:
                continue
            permission_row = CollectionPermission(
                user_id=item.user_id,
                collection_id=collection_id,
                can_read=item.can_read,
                can_write=item.can_write,
            )
            session.add(permission_row)
        else:
            permission_row.can_read = item.can_read
            permission_row.can_write = item.can_write
    await session.flush()


async def create_rollback_draft(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    version: int,
) -> Draft:
    draft = await versions_service.create_rollback_draft(session, ctx, principal, collection, version)
    audit.record(
        session,
        actor=principal.actor,
        operation="collection.rollback_draft",
        target=f"collection:{collection.slug}",
        details={"version": version, "draft_id": draft.id},
    )
    await session.commit()
    return draft
