from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.modules_registry import JobHandler
from crm_core.security import Principal
from crm_core.services import audit
from crm_domain.common import iso, paginate, run_idempotent
from crm_domain.task_queue.models import Job

JOB_STATUSES: tuple[str, ...] = ("queued", "running", "succeeded", "failed", "dead")
RETRYABLE_STATUSES = frozenset({"queued", "running"})
RETRY_ALLOWED_STATUSES = frozenset({"dead", "failed"})
logger = logging.getLogger("crm_domain.task_queue")


def serialize_job(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "kind": job.kind,
        "payload": dict(job.payload or {}),
        "status": job.status,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "run_at": iso(job.run_at),
        "locked_by": job.locked_by,
        "locked_until": iso(job.locked_until),
        "last_error": job.last_error,
        "finished_at": iso(job.finished_at),
        "created_at": iso(job.created_at),
        "updated_at": iso(job.updated_at),
        "tenant_id": job.tenant_id,
    }


async def enqueue(
    session: AsyncSession,
    *,
    kind: str,
    payload: dict[str, Any],
    run_at: datetime | None = None,
    max_attempts: int = 3,
    tenant_id: int | None = None,
) -> Job:
    if not kind.strip():
        raise ValidationError("Укажите вид фоновой задачи", details={"field": "kind"})
    if max_attempts < 1:
        raise ValidationError("max_attempts должен быть не меньше 1", details={"field": "max_attempts"})
    options: dict[str, Any] = {
        "kind": kind.strip(),
        "payload": dict(payload),
        "status": "queued",
        "attempts": 0,
        "max_attempts": max_attempts,
        "run_at": run_at or utcnow(),
    }
    if tenant_id is not None:
        options["tenant_id"] = tenant_id
    job = Job(**options)
    session.add(job)
    await session.flush()
    return job


def handler_map(ctx: AppContext) -> dict[str, JobHandler]:
    handlers: dict[str, JobHandler] = {}
    for module in ctx.app_modules:
        for spec in module.job_handlers:
            handlers[spec.kind] = spec.handler
    return handlers


async def recover_stale(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> list[Job]:
    moment = now or utcnow()
    rows = list(
        (await session.scalars(
            select(Job).where(
                Job.status == "running",
                Job.locked_until.is_not(None),
                Job.locked_until < moment,
            ),
        )).all(),
    )
    recovered: list[Job] = []
    for job in rows:
        job.locked_by = None
        job.locked_until = None
        job.updated_at = moment
        if job.attempts >= job.max_attempts:
            job.status = "dead"
            job.finished_at = moment
            job.last_error = "Истекла блокировка воркера после исчерпания попыток"
        else:
            job.status = "queued"
            job.run_at = moment
            job.last_error = "Истекла блокировка воркера, задача возвращена в очередь"
        recovered.append(job)
    if recovered:
        await session.flush()
    return recovered


async def claim_next(
    session: AsyncSession,
    *,
    worker_id: str,
    lock_seconds: int,
    now: datetime | None = None,
) -> Job | None:
    moment = now or utcnow()
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = (
            select(Job)
            .where(Job.status == "queued", Job.run_at <= moment)
            .order_by(Job.run_at, Job.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        job = await session.scalar(statement)
        if job is None:
            return None
        job.status = "running"
        job.attempts = job.attempts + 1
        job.locked_by = worker_id
        job.locked_until = moment + timedelta(seconds=lock_seconds)
        job.updated_at = moment
        await session.flush()
        return job
    candidate = (
        select(Job.id)
        .where(Job.status == "queued", Job.run_at <= moment)
        .order_by(Job.run_at, Job.id)
        .limit(1)
        .scalar_subquery()
    )
    lock_until = moment + timedelta(seconds=lock_seconds)
    result = await session.execute(
        update(Job)
        .where(Job.id == candidate, Job.status == "queued")
        .values(
            status="running",
            attempts=Job.attempts + 1,
            locked_by=worker_id,
            locked_until=lock_until,
            updated_at=moment,
        )
        .returning(Job.id)
        .execution_options(synchronize_session=False),
    )
    row = result.first()
    if row is None:
        return None
    job_id = int(row[0])
    await session.flush()
    return await session.get(Job, job_id)


def _retry_delay(attempts: int, base_seconds: int) -> timedelta:
    exponent = max(attempts - 1, 0)
    return timedelta(seconds=base_seconds * (2 ** exponent))


async def process_once(
    ctx: AppContext,
    *,
    worker_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    moment = now or utcnow()
    worker = worker_id or f"worker-{uuid4().hex[:12]}"
    async with ctx.session_factory() as session:
        await recover_stale(session, now=moment)
        job = await claim_next(
            session,
            worker_id=worker,
            lock_seconds=ctx.settings.task_queue_lock_seconds,
            now=moment,
        )
        if job is None:
            await session.commit()
            return None
        claimed = serialize_job(job)
        job_id = job.id
        await session.commit()
    handlers = handler_map(ctx)
    handler = handlers.get(str(claimed["kind"]))
    error: BaseException | None = None
    if handler is None:
        error = LookupError(f"Нет обработчика задачи для вида «{claimed['kind']}»")
    else:
        try:
            await handler(ctx, dict(claimed["payload"]))
        except Exception as exc:
            error = exc
    async with ctx.session_factory() as session:
        job = await session.get(Job, job_id)
        if job is None:
            return None
        finished = moment
        if error is None:
            job.status = "succeeded"
            job.finished_at = finished
            job.last_error = None
            job.locked_by = None
            job.locked_until = None
        elif isinstance(error, LookupError):
            job.status = "failed"
            job.finished_at = finished
            job.last_error = str(error)
            job.locked_by = None
            job.locked_until = None
        else:
            message = str(error) or type(error).__name__
            job.last_error = message
            job.locked_by = None
            job.locked_until = None
            if job.attempts >= job.max_attempts:
                job.status = "dead"
                job.finished_at = finished
            else:
                job.status = "queued"
                job.run_at = finished + _retry_delay(
                    job.attempts,
                    ctx.settings.task_queue_retry_base_seconds,
                )
        job.updated_at = finished
        await session.flush()
        payload = serialize_job(job)
        await session.commit()
        return payload


async def run_worker(ctx: AppContext) -> None:
    while True:
        try:
            processed = await process_once(ctx)
        except Exception:
            logger.exception("task_queue_worker_error")
            processed = None
        if processed is None:
            await asyncio.sleep(ctx.settings.task_queue_poll_seconds)


async def status_stats(session: AsyncSession) -> dict[str, int]:
    stats = {status: 0 for status in JOB_STATUSES}
    rows = (
        await session.execute(select(Job.status, func.count(Job.id)).group_by(Job.status))
    ).all()
    total = 0
    for status, count in rows:
        key = str(status)
        stats[key] = int(count)
        total += int(count)
    stats["total"] = total
    return stats


async def list_jobs(
    session: AsyncSession,
    *,
    status: str | None = None,
    kind: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(Job)
    if status:
        if status not in JOB_STATUSES:
            raise ValidationError(
                "Неизвестный статус задачи",
                details={"status": status, "available": list(JOB_STATUSES)},
            )
        statement = statement.where(Job.status == status)
    if kind:
        statement = statement.where(Job.kind == kind)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Job.id,
        secret="crm-jobs",
        scope="crm.jobs.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_job(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def overview(
    session: AsyncSession,
    *,
    status: str | None = None,
    kind: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    stats = await status_stats(session)
    next_run_at = await session.scalar(
        select(func.min(Job.run_at)).where(Job.status == "queued"),
    )
    dead_rows = list(
        (await session.scalars(
            select(Job).where(Job.status == "dead").order_by(Job.updated_at.desc(), Job.id.desc()).limit(50),
        )).all(),
    )
    listing = await list_jobs(
        session,
        status=status,
        kind=kind,
        cursor=cursor,
        limit=limit,
    )
    return {
        "stats": stats,
        "queue": {
            "queued": stats.get("queued", 0),
            "running": stats.get("running", 0),
            "next_run_at": iso(next_run_at),
        },
        "dead_letter": [serialize_job(row) for row in dead_rows],
        **listing,
    }


async def get_job(session: AsyncSession, job_id: int) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        raise NotFound(f"Задача {job_id} не найдена", details={"job_id": job_id})
    return job


async def retry_job(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    job_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        job = await get_job(session, job_id)
        if job.status not in RETRY_ALLOWED_STATUSES:
            raise ValidationError(
                "Повторить можно только задачу из dead-letter",
                details={"job_id": job_id, "status": job.status, "available": sorted(RETRY_ALLOWED_STATUSES)},
            )
        now = utcnow()
        job.status = "queued"
        job.attempts = 0
        job.run_at = now
        job.locked_by = None
        job.locked_until = None
        job.last_error = None
        job.finished_at = None
        job.updated_at = now
        await session.flush()
        response = serialize_job(job)
        audit.record(
            session,
            actor=principal.actor,
            operation="job.retry",
            target=f"job:{job.id}",
            details={"kind": job.kind},
        )
        return response, str(job.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.jobs.retry",
        idempotency_key=idempotency_key,
        payload={"job_id": job_id},
        resource_type="job",
        operation="job.retry",
        target=f"job:{job_id}",
        action=action,
    )
