from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient
from helpers import (
    FIELD_MODULES_DIR,
    agent_headers,
    apply_draft,
    build_app,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    make_settings,
    preview_draft,
    run_async,
)
from sqlalchemy import func, select

from crm_core.cli import main as cli_main
from crm_core.config import get_settings
from crm_core.models import DataSnapshot, MigrationJob, Record
from crm_core.services import migrations as migrations_service


def _settings(tmp_path, **kwargs):
    return make_settings(
        tmp_path,
        name="migrations.db",
        migration_inline_limit=kwargs.get("inline_limit", 2),
        migration_batch_size=kwargs.get("batch_size", 2),
        migration_worker_enabled=False,
    )


def _prepare_text_collection(client, slug: str, count: int) -> list[dict]:
    make_collection(
        client,
        slug=slug,
        name="Сделки",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    created: list[dict] = []
    for index in range(count):
        response = insert_record(client, slug, {"title": str((index + 1) * 10)})
        assert response.status_code == 201, response.text
        created.append(response.json())
    return created


def _type_change_draft(client, slug: str) -> dict:
    return create_draft(
        client,
        [{"op": "update_field", "slug": slug, "key": "title", "type": "number"}],
    )


def test_large_collection_migration_runs_in_background_batches(tmp_path):
    settings = _settings(tmp_path, inline_limit=2, batch_size=2)
    app = build_app(settings)
    with TestClient(app) as client:
        records = _prepare_text_collection(client, "deals", 5)
        draft = _type_change_draft(client, "deals")
        preview = preview_draft(client, draft["id"])["preview"]
        warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
        assert warning["records_with_values"] == 5
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        result = applied.json()["result"]
        assert len(result["migrations"]) == 1
        job_id = result["migrations"][0]["id"]
        assert result["migrations"][0]["status"] == "pending"

        migration = client.get("/api/migrations", headers=agent_headers())
        assert migration.status_code == 200
        payload = migration.json()
        assert payload["total"] == 1
        job = payload["items"][0]
        assert job["id"] == job_id
        assert job["status"] == "pending"
        assert job["collection"] == "deals"
        assert job["operation"] == "type_change"
        assert job["total"] == 5
        assert job["processed"] == 0
        assert job["batch_size"] == 2
        assert job["schema_version"] == 2

        collection = collection_schema(client, "deals")
        assert collection["fields"][0]["type"] == "number"
        before = {item["id"]: item for item in list_records(client, "deals")["items"]}
        for record in records:
            assert before[record["id"]]["data"]["title"] == record["data"]["title"]
            assert before[record["id"]]["schema_version"] == 1

        ctx = client.app.state.ctx
        completed = run_async(migrations_service.run_pending(ctx))
        assert len(completed) == 1
        assert completed[0]["status"] == "completed"
        assert completed[0]["processed"] == 5
        after = {item["id"]: item for item in list_records(client, "deals")["items"]}
        for record in records:
            assert after[record["id"]]["data"]["title"] == int(record["data"]["title"])
            assert isinstance(after[record["id"]]["data"]["title"], int)
            assert after[record["id"]]["schema_version"] == 2
        async def _completed_state() -> tuple[list[int], int]:
            async with ctx.session_factory() as session:
                versions = list((await session.scalars(select(Record.schema_version))).all())
                audits = (await session.scalars(
                    select(MigrationJob).where(MigrationJob.status == "completed"),
                )).all()
                return versions, len(audits)

        versions, audit_count = run_async(_completed_state())
        assert set(versions) == {2}
        assert audit_count == 1
        completed_list = client.get(
            "/api/migrations",
            params={"status": "completed"},
            headers=agent_headers(),
        ).json()
        assert completed_list["total"] == 1
        assert completed_list["items"][0]["finished_at"] is not None


def test_small_collection_migration_stays_inline(tmp_path):
    settings = _settings(tmp_path, inline_limit=2, batch_size=2)
    app = build_app(settings)
    with TestClient(app) as client:
        records = _prepare_text_collection(client, "deals", 2)
        draft = _type_change_draft(client, "deals")
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        result = applied.json()["result"]
        assert "migrations" not in result
        after = {item["id"]: item for item in list_records(client, "deals")["items"]}
        for record in records:
            assert after[record["id"]]["data"]["title"] == int(record["data"]["title"])
            assert after[record["id"]]["schema_version"] == 2
        ctx = client.app.state.ctx
        async def _job_count() -> int:
            async with ctx.session_factory() as session:
                return int(await session.scalar(select(func.count()).select_from(MigrationJob)) or 0)

        assert run_async(_job_count()) == 0


def test_rename_and_remove_in_background_update_values_and_indexes(tmp_path):
    settings = _settings(tmp_path, inline_limit=2, batch_size=2)
    app = build_app(settings)
    with TestClient(app) as client:
        make_collection(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {
                    "key": "title",
                    "label": "Название",
                    "type": "text",
                    "config": {"indexed": True},
                },
                {"key": "old", "label": "Старое", "type": "text"},
            ],
        )
        for index in range(5):
            assert (
                insert_record(
                    client,
                    "deals",
                    {"title": f"T{index}", "old": f"O{index}"},
                ).status_code
                == 201
            )
        rename = create_draft(
            client,
            [{"op": "rename_field", "slug": "deals", "key": "title", "new_key": "name"}],
        )
        applied = apply_draft(client, rename["id"])
        assert applied.status_code == 200, applied.text
        assert applied.json()["result"]["migrations"]
        before = list_records(client, "deals")["items"]
        assert all("name" not in item["data"] for item in before)
        ctx = client.app.state.ctx
        run_async(migrations_service.run_pending(ctx))
        after = list_records(client, "deals")["items"]
        assert [item["data"]["name"] for item in after] == [f"T{i}" for i in range(5)]
        assert all("title" not in item["data"] for item in after)

        remove = create_draft(
            client,
            [{"op": "remove_field", "slug": "deals", "key": "old"}],
        )
        applied_remove = apply_draft(client, remove["id"], confirm=True)
        assert applied_remove.status_code == 200, applied_remove.text
        assert applied_remove.json()["result"]["migrations"]
        run_async(migrations_service.run_pending(ctx))
        removed = list_records(client, "deals")["items"]
        assert all("old" not in item["data"] for item in removed)

        sqlite_indexes = client.get(
            "/api/collections/deals",
            headers=agent_headers(),
        ).json()
        assert sqlite_indexes["schema_version"] == 3


def test_background_migration_failure_records_reason_and_keeps_data(tmp_path, monkeypatch):
    settings = _settings(tmp_path, inline_limit=2, batch_size=2)
    app = build_app(settings)
    with TestClient(app) as client:
        _prepare_text_collection(client, "deals", 5)
        draft = _type_change_draft(client, "deals")
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        job_id = applied.json()["result"]["migrations"][0]["id"]
        ctx = client.app.state.ctx

        async def _fail(*_args, **_kwargs):
            raise RuntimeError("batch failed")

        monkeypatch.setattr(
            migrations_service.record_indexes,
            "sync_collection_indexes",
            _fail,
        )
        failed = run_async(migrations_service.run_job(ctx, job_id))
        assert failed is not None
        assert failed["status"] == "failed"
        assert "batch failed" in failed["error"]
        assert failed["finished_at"] is not None
        async def _failed_state() -> tuple[int, int]:
            async with ctx.session_factory() as session:
                records_total = await session.scalar(select(func.count()).select_from(Record))
                snapshots = (await session.scalars(select(DataSnapshot))).all()
                return int(records_total or 0), len(snapshots)

        records_total, snapshot_count = run_async(_failed_state())
        assert records_total == 5
        assert snapshot_count > 0
        listed = client.get(
            "/api/migrations",
            params={"status": "failed"},
            headers=agent_headers(),
        ).json()
        assert listed["total"] == 1


def test_cli_lists_and_runs_migrations(tmp_path, monkeypatch, capsys):
    settings = _settings(tmp_path, inline_limit=2, batch_size=2)
    app = build_app(settings)
    with TestClient(app) as client:
        _prepare_text_collection(client, "deals", 5)
        draft = _type_change_draft(client, "deals")
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
    monkeypatch.setenv("DATABASE_URL", settings.database_url)
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    capsys.readouterr()
    get_settings.cache_clear()
    try:
        assert cli_main(["migrations", "list"]) == 0
        listed = json.loads(capsys.readouterr().out)
        assert listed["total"] == 1
        assert listed["items"][0]["status"] == "pending"
        assert cli_main(["migrations", "run"]) == 0
        ran = json.loads(capsys.readouterr().out)
        assert ran["items"][0]["status"] == "completed"
    finally:
        get_settings.cache_clear()


def test_lifespan_worker_processes_pending_jobs(tmp_path):
    settings = make_settings(
        tmp_path,
        name="worker.db",
        migration_inline_limit=2,
        migration_batch_size=2,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        records = _prepare_text_collection(client, "deals", 5)
        draft = _type_change_draft(client, "deals")
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        deadline = time.monotonic() + 5
        status = "pending"
        while time.monotonic() < deadline:
            listing = client.get("/api/migrations", headers=agent_headers()).json()
            if listing["items"]:
                status = listing["items"][0]["status"]
                if status in {"completed", "failed"}:
                    break
            time.sleep(0.05)
        assert status == "completed"
        after = {item["id"]: item for item in list_records(client, "deals")["items"]}
        for record in records:
            assert after[record["id"]]["data"]["title"] == int(record["data"]["title"])
            assert after[record["id"]]["schema_version"] == 2
