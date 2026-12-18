from __future__ import annotations

import asyncio
import logging
import queue
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import CrmError
from ..models import MigrationJob, Record, utcnow
from ..security import Principal
from ..tenancy import set_session_tenant
from . import audit, record_indexes

logger = logging.getLogger(__name__)


@dataclass
class IndexField:
    key: str
    type: str
    config: dict[str, Any]


def serialize_job(job: MigrationJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "collection": job.collection_slug,
        "collection_id": job.collection_id,
        "operation": job.operation,
        "status": job.status,
        "total": job.total,
        "processed": job.processed,
        "batch_size": job.batch_size,
        "schema_version": job.schema_version,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }


async def create_job(
    session: AsyncSession,
    *,
    collection_id: int,
    collection_slug: str,
    operations: list[dict[str, Any]],
    old_index_fields: list[dict[str, Any]],
    new_index_fields: list[dict[str, Any]],
    schema_version: int,
    total: int,
    batch_size: int,
    principal: Principal,
) -> MigrationJob:
    kinds = sorted({str(operation.get("kind")) for operation in operations})
    job = MigrationJob(
        collection_id=collection_id,
        collection_slug=collection_slug,
        operation=",".join(kinds),
        status="pending",
        total=total,
        processed=0,
        batch_size=batch_size,
        schema_version=schema_version,
        payload={
            "operations": operations,
            "old_index_fields": old_index_fields,
            "new_index_fields": new_index_fields,
        },
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
    )
    session.add(job)
    await session.flush()
    return job


async def list_jobs(
    session: AsyncSession,
    *,
    status: str | None = None,
    collection_slug: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[MigrationJob], int]:
    statement = select(MigrationJob)
    count_statement = select(func.count()).select_from(MigrationJob)
    if status is not None:
        statement = statement.where(MigrationJob.status == status)
        count_statement = count_statement.where(MigrationJob.status == status)
    if collection_slug is not None:
        statement = statement.where(MigrationJob.collection_slug == collection_slug)
        count_statement = count_statement.where(
            MigrationJob.collection_slug == collection_slug,
        )
    total = int(await session.scalar(count_statement) or 0)
    rows = list(
        (await session.scalars(
            statement.order_by(MigrationJob.id.desc()).limit(limit).offset(offset),
        )).all(),
    )
    return rows, total


def _convert_value(
    ctx: AppContext,
    operation: dict[str, Any],
    value: Any,
) -> tuple[bool, Any]:
    handler = ctx.registry.resolve_value_migration(
        str(operation.get("old_type") or ""),
        str(operation.get("new_type") or ""),
    )
    if handler is None:
        return False, None
    raw_config = operation.get("config")
    config: dict[str, Any] = dict(raw_config) if isinstance(raw_config, dict) else {}
    try:
        migrated = ctx.registry.migrate_value(handler, value, config)
    except CrmError:
        return False, None
    if migrated is None:
        return False, None
    try:
        converted = ctx.registry.validate_value(
            str(operation.get("new_type") or ""),
            migrated,
            config,
        )
    except CrmError:
        return False, None
    return True, converted


def _apply_operations(
    ctx: AppContext,
    operations: list[dict[str, Any]],
    source: dict[str, Any],
    counts: dict[str, int],
) -> tuple[dict[str, Any], bool]:
    data = dict(source)
    changed = False
    for operation in operations:
        kind = operation.get("kind")
        if kind == "rename":
            old_key = str(operation.get("from") or "")
            new_key = str(operation.get("to") or "")
            if old_key and old_key in data:
                data[new_key] = data.pop(old_key)
                changed = True
        elif kind == "remove":
            key = str(operation.get("key") or "")
            if key in data:
                if data.get(key) not in (None, "", [], {}):
                    counts["records_with_values"] += 1
                data.pop(key)
                counts["records_affected"] += 1
                changed = True
        elif kind == "type_change":
            key = str(operation.get("key") or "")
            if key not in data:
                continue
            value = data.get(key)
            if value in (None, ""):
                continue
            counts["records_affected"] += 1
            converted, migrated = _convert_value(ctx, operation, value)
            if converted:
                data[key] = migrated
                counts["migrated"] += 1
            else:
                data[key] = None
                counts["values_reset"] += 1
            changed = True
    return data, changed


def _payload_index_fields(value: Any) -> list[IndexField]:
    if not isinstance(value, list):
        return []
    fields: list[IndexField] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        field_type = item.get("type")
        config = item.get("config")
        if isinstance(key, str) and isinstance(field_type, str):
            fields.append(
                IndexField(
                    key=key,
                    type=field_type,
                    config=dict(config) if isinstance(config, dict) else {},
                ),
            )
    return fields


async def _fail_job(ctx: AppContext, job_id: int, exc: Exception) -> dict[str, Any] | None:
    async with ctx.session_factory() as session:
        job = await session.get(MigrationJob, job_id)
        if job is None:
            return None
        set_session_tenant(session, job.tenant_id)
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = utcnow()
        audit.record(
            session,
            actor=audit.Actor(actor_type=job.actor_type or "system", actor_id=job.actor_id),
            operation="migration.fail",
            target=f"migration:{job.id}",
            result=audit.FAILURE,
            reason=str(exc),
            details={"job_id": job.id, "collection": job.collection_slug},
        )
        await session.commit()
        return serialize_job(job)


async def run_job(ctx: AppContext, job_id: int) -> dict[str, Any] | None:
    async with ctx.session_factory() as session:
        job = await session.get(MigrationJob, job_id)
        if job is None:
            return None
        set_session_tenant(session, job.tenant_id)
        if job.status in {"completed", "failed"}:
            return serialize_job(job)
        job.status = "running"
        if job.started_at is None:
            job.started_at = utcnow()
        await session.commit()
        collection_id = job.collection_id
        target_version = job.schema_version
        payload = dict(job.payload or {})
        raw_operations = payload.get("operations")
        operations = (
            [dict(item) for item in raw_operations if isinstance(item, dict)]
            if isinstance(raw_operations, list)
            else []
        )
        batch_size = max(1, int(job.batch_size or ctx.settings.migration_batch_size))
        counts = {"records_affected": 0, "records_with_values": 0, "migrated": 0, "values_reset": 0}
        try:
            if collection_id is not None:
                while True:
                    records = list(
                        (await session.scalars(
                            select(Record)
                            .where(
                                Record.collection_id == collection_id,
                                Record.schema_version != target_version,
                            )
                            .order_by(Record.id)
                            .limit(batch_size),
                        )).all(),
                    )
                    if not records:
                        break
                    for record in records:
                        data, changed = _apply_operations(
                            ctx,
                            operations,
                            dict(record.data or {}),
                            counts,
                        )
                        if changed:
                            record.data = data
                            record.updated_at = utcnow()
                        record.schema_version = target_version
                    current = await session.get(MigrationJob, job_id)
                    if current is not None:
                        current.processed = int(current.processed) + len(records)
                    await session.commit()
                old_fields = _payload_index_fields(payload.get("old_index_fields"))
                new_fields = _payload_index_fields(payload.get("new_index_fields"))
                changes = await record_indexes.sync_collection_indexes(
                    session,
                    collection_id,
                    old_fields,
                    new_fields,
                    ctx.registry,
                )
                payload["index_changes"] = changes
            finished = await session.get(MigrationJob, job_id)
            if finished is None:
                return None
            finished.status = "completed"
            finished.finished_at = utcnow()
            payload["result"] = counts
            finished.payload = payload
            audit.record(
                session,
                actor=audit.Actor(
                    actor_type=finished.actor_type or "system",
                    actor_id=finished.actor_id,
                ),
                operation="migration.complete",
                target=f"migration:{finished.id}",
                details={
                    "job_id": finished.id,
                    "collection": finished.collection_slug,
                    "processed": finished.processed,
                    **counts,
                },
            )
            await session.commit()
            return serialize_job(finished)
        except Exception as exc:
            await session.rollback()
            return await _fail_job(ctx, job_id, exc)


async def requeue_jobs(ctx: AppContext) -> list[int]:
    async with ctx.session_factory() as session:
        await session.execute(
            update(MigrationJob)
            .where(MigrationJob.status == "running")
            .values(status="pending"),
        )
        ids = list(
            (await session.scalars(
                select(MigrationJob.id)
                .where(MigrationJob.status == "pending")
                .order_by(MigrationJob.id),
            )).all(),
        )
        await session.commit()
        return [int(job_id) for job_id in ids]


def enqueue_jobs(ctx: AppContext, job_ids: list[int]) -> None:
    for job_id in job_ids:
        ctx.migration_queue.put(job_id)


async def run_pending(ctx: AppContext, job_id: int | None = None) -> list[dict[str, Any]]:
    if job_id is not None:
        result = await run_job(ctx, job_id)
        return [result] if result is not None else []
    ids = await requeue_jobs(ctx)
    results: list[dict[str, Any]] = []
    for pending_id in ids:
        result = await run_job(ctx, pending_id)
        if result is not None:
            results.append(result)
    return results


async def run_worker(ctx: AppContext) -> None:
    recovered = await requeue_jobs(ctx)
    enqueue_jobs(ctx, recovered)
    while True:
        try:
            job_id = ctx.migration_queue.get_nowait()
        except queue.Empty:
            await asyncio.sleep(0.05)
            continue
        try:
            await run_job(ctx, job_id)
        except Exception:
            logger.exception("migration_worker_failed", extra={"job_id": job_id})
