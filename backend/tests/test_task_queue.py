from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from helpers import (
    AGENT_KEY,
    FIELD_MODULES_DIR,
    audit_entries,
    build_app,
    login,
    make_settings,
)
from pg_helpers import open_pg_client, pg_settings, upgrade_db
from sqlalchemy import select

from crm_core.app_modules import build_builtin_registry
from crm_core.cli import main as cli_main
from crm_core.config import get_settings
from crm_core.context import AppContext
from crm_core.models import utcnow
from crm_core.modules_registry import BUILTIN_MODULE_NAMES, JobHandlerSpec, ModuleSpec
from crm_domain.task_queue import service as queue_service
from crm_domain.task_queue.models import Job

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _app_with_handler(
    tmp_path: Any,
    handler: Any,
    *,
    kind: str = "test.echo",
    name: str = "queue.db",
    **settings_kwargs: Any,
) -> Any:
    registry = build_builtin_registry()
    registry.register(
        ModuleSpec(
            name="test_jobs",
            title="Тестовые задачи очереди",
            job_handlers=(JobHandlerSpec(kind=kind, handler=handler),),
        ),
    )
    settings = make_settings(
        tmp_path,
        name=name,
        task_queue_worker_enabled=False,
        enabled_modules=[*BUILTIN_MODULE_NAMES, "test_jobs"],
        **settings_kwargs,
    )
    return build_app(settings, module_registry=registry)


def _enqueue(
    ctx: AppContext,
    *,
    kind: str,
    payload: dict[str, Any],
    run_at: datetime | None = None,
    max_attempts: int = 3,
) -> int:
    async def inner() -> int:
        async with ctx.session_factory() as session:
            job = await queue_service.enqueue(
                session,
                kind=kind,
                payload=payload,
                run_at=run_at,
                max_attempts=max_attempts,
            )
            await session.commit()
            return int(job.id)

    return asyncio.run(inner())


def _job(ctx: AppContext, job_id: int) -> Job:
    async def inner() -> Job:
        async with ctx.session_factory() as session:
            job = await session.get(Job, job_id)
            assert job is not None
            return job

    return asyncio.run(inner())


def _overview(ctx: AppContext) -> dict[str, Any]:
    async def inner() -> dict[str, Any]:
        async with ctx.session_factory() as session:
            return await queue_service.overview(session)

    return asyncio.run(inner())


def test_job_runs_and_records_success(tmp_path) -> None:
    seen: list[dict[str, Any]] = []

    async def handler(ctx: AppContext, payload: dict[str, Any]) -> None:
        del ctx
        seen.append(payload)

    app = _app_with_handler(tmp_path, handler)
    ctx = app.state.ctx
    job_id = _enqueue(ctx, kind="test.echo", payload={"value": 42})
    result = asyncio.run(queue_service.process_once(ctx, worker_id="worker-a", now=utcnow()))
    assert result is not None
    assert result["id"] == job_id
    assert result["status"] == "succeeded"
    assert result["attempts"] == 1
    assert result["locked_by"] is None
    assert result["finished_at"] is not None
    assert seen == [{"value": 42}]
    job = _job(ctx, job_id)
    assert job.status == "succeeded"
    assert job.last_error is None
    assert asyncio.run(queue_service.process_once(ctx)) is None


def test_job_exponential_retries_and_dead_letter(tmp_path) -> None:
    async def handler(ctx: AppContext, payload: dict[str, Any]) -> None:
        del ctx, payload
        raise RuntimeError("сбой обработчика")

    app = _app_with_handler(tmp_path, handler, task_queue_retry_base_seconds=10)
    ctx = app.state.ctx
    now = utcnow().replace(microsecond=0)
    job_id = _enqueue(
        ctx,
        kind="test.echo",
        payload={"value": 1},
        run_at=now,
        max_attempts=2,
    )
    first = asyncio.run(queue_service.process_once(ctx, now=now))
    assert first is not None
    assert first["status"] == "queued"
    assert first["attempts"] == 1
    assert first["last_error"] == "сбой обработчика"
    first_run_at = datetime.fromisoformat(first["run_at"] or "")
    assert first_run_at >= now + timedelta(seconds=10)
    too_early = asyncio.run(queue_service.process_once(ctx, now=now + timedelta(seconds=5)))
    assert too_early is None
    second = asyncio.run(
        queue_service.process_once(ctx, now=now + timedelta(seconds=11)),
    )
    assert second is not None
    assert second["status"] == "dead"
    assert second["attempts"] == 2
    assert second["finished_at"] is not None
    overview = _overview(ctx)
    assert overview["stats"]["dead"] == 1
    assert [item["id"] for item in overview["dead_letter"]] == [job_id]


def test_missing_handler_marks_job_failed(tmp_path) -> None:
    async def handler(ctx: AppContext, payload: dict[str, Any]) -> None:
        del ctx, payload

    app = _app_with_handler(tmp_path, handler)
    ctx = app.state.ctx
    job_id = _enqueue(ctx, kind="unknown.kind", payload={})
    result = asyncio.run(queue_service.process_once(ctx, now=utcnow()))
    assert result is not None
    assert result["id"] == job_id
    assert result["status"] == "failed"
    assert "Нет обработчика" in str(result["last_error"])
    assert _job(ctx, job_id).status == "failed"


def test_claim_locks_job_and_stale_recovery(tmp_path) -> None:
    async def handler(ctx: AppContext, payload: dict[str, Any]) -> None:
        del ctx, payload

    app = _app_with_handler(tmp_path, handler)
    ctx = app.state.ctx
    now = utcnow().replace(microsecond=0)

    async def claim_twice() -> tuple[int | None, int | None, str | None]:
        async with ctx.session_factory() as first:
            claimed = await queue_service.claim_next(
                first,
                worker_id="worker-1",
                lock_seconds=60,
                now=now,
            )
            first_id = claimed.id if claimed is not None else None
            locked_until = claimed.locked_until if claimed is not None else None
            await first.commit()
        async with ctx.session_factory() as second:
            again = await queue_service.claim_next(
                second,
                worker_id="worker-2",
                lock_seconds=60,
                now=now,
            )
            second_id = again.id if again is not None else None
            await second.commit()
        return first_id, second_id, locked_until.isoformat() if locked_until else None

    job_id = _enqueue(ctx, kind="test.echo", payload={}, run_at=now)
    first_id, second_id, locked_until = asyncio.run(claim_twice())
    assert first_id == job_id
    assert second_id is None
    assert locked_until is not None
    claimed = _job(ctx, job_id)
    assert claimed.status == "running"
    assert claimed.locked_by == "worker-1"
    assert claimed.attempts == 1

    async def recover() -> tuple[str, str | None]:
        async with ctx.session_factory() as session:
            claimed_row = await session.get(Job, job_id)
            assert claimed_row is not None
            claimed_row.locked_until = now - timedelta(seconds=1)
            await session.flush()
            recovered = await queue_service.recover_stale(session, now=now)
            assert len(recovered) == 1
            await session.commit()
            row = await session.get(Job, job_id)
            assert row is not None
            return row.status, row.locked_by

    status, locked_by = asyncio.run(recover())
    assert status == "queued"
    assert locked_by is None

    async def stale_dead() -> str:
        async with ctx.session_factory() as session:
            row = await session.get(Job, job_id)
            assert row is not None
            row.status = "running"
            row.attempts = row.max_attempts
            row.locked_by = "worker-9"
            row.locked_until = now - timedelta(seconds=1)
            await session.flush()
            await queue_service.recover_stale(session, now=now)
            await session.commit()
            fresh = await session.get(Job, job_id)
            assert fresh is not None
            return fresh.status

    assert asyncio.run(stale_dead()) == "dead"


def test_jobs_api_monitoring_and_retry(tmp_path) -> None:
    async def handler(ctx: AppContext, payload: dict[str, Any]) -> None:
        del ctx, payload
        raise RuntimeError("сбой")

    app = _app_with_handler(tmp_path, handler)
    ctx = app.state.ctx
    now = utcnow()
    job_id = _enqueue(ctx, kind="test.echo", payload={}, run_at=now, max_attempts=1)
    processed = asyncio.run(queue_service.process_once(ctx, now=now))
    assert processed is not None
    assert processed["status"] == "dead"
    with TestClient(app) as client:
        admin = login(client)
        jobs = client.get("/api/jobs", headers=HEADERS)
        assert jobs.status_code == 200, jobs.text
        payload = jobs.json()
        assert payload["stats"]["dead"] == 1
        assert payload["stats"]["total"] == 1
        assert payload["queue"]["queued"] == 0
        assert [item["id"] for item in payload["dead_letter"]] == [job_id]
        filtered = client.get("/api/jobs", params={"status": "dead"}, headers=HEADERS).json()
        assert [item["id"] for item in filtered["items"]] == [job_id]
        retry = client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS)
        assert retry.status_code == 200, retry.text
        assert retry.json()["status"] == "queued"
        assert retry.json()["attempts"] == 0
        assert retry.json()["last_error"] is None
        operations = {entry["operation"] for entry in audit_entries(client, headers=admin)}
        assert "job.retry" in operations
        active = client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS)
        assert active.status_code == 422
        missing = client.post("/api/jobs/99999/retry", headers=HEADERS)
        assert missing.status_code == 404
        bad_status = client.get("/api/jobs", params={"status": "bad"}, headers=HEADERS)
        assert bad_status.status_code == 422


def test_cli_jobs_list_and_run_once(tmp_path, monkeypatch, capsys) -> None:
    db_path = tmp_path / "cli-jobs.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    monkeypatch.delenv("CRM_ENABLED_MODULES", raising=False)
    get_settings.cache_clear()
    try:
        assert cli_main(["init"]) == 0
        capsys.readouterr()
        settings = get_settings()
        ctx = AppContext.build(settings)
        job_id = _enqueue(
            ctx,
            kind="crm.task.reminder",
            payload={"reminder_id": 999999},
        )
        assert cli_main(["jobs", "list"]) == 0
        listed = json.loads(capsys.readouterr().out)
        assert listed["stats"]["queued"] == 1
        assert listed["items"][0]["id"] == job_id
        assert cli_main(["jobs", "run-once"]) == 0
        processed = json.loads(capsys.readouterr().out)
        assert processed["processed"] is True
        assert processed["job"]["status"] == "succeeded"
        assert cli_main(["jobs", "list", "--status", "succeeded"]) == 0
        after = json.loads(capsys.readouterr().out)
        assert after["stats"]["succeeded"] == 1
    finally:
        get_settings.cache_clear()


@pytest.mark.pg
async def test_postgres_skip_locked_claim(pg_url: str, tmp_path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, task_queue_worker_enabled=False)
    now = utcnow().replace(microsecond=0)
    async with open_pg_client(settings) as (_client, app):
        ctx = app.state.ctx
        async with ctx.session_factory() as session:
            created = await queue_service.enqueue(
                session,
                kind="crm.task.reminder",
                payload={"reminder_id": 999999},
                run_at=now,
                tenant_id=1,
            )
            job_id = int(created.id)
            await session.commit()

        async with ctx.session_factory() as first:
            claimed = await queue_service.claim_next(
                first,
                worker_id="pg-worker-1",
                lock_seconds=60,
                now=now,
            )
            assert claimed is not None
            assert claimed.id == job_id
            async with ctx.session_factory() as second:
                skipped = await queue_service.claim_next(
                    second,
                    worker_id="pg-worker-2",
                    lock_seconds=60,
                    now=now,
                )
                assert skipped is None
            await first.commit()

        async with ctx.session_factory() as session:
            row = await session.scalar(select(Job).where(Job.id == job_id))
            assert row is not None
            assert row.status == "running"
            assert row.locked_by == "pg-worker-1"
