from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pg_helpers import (
    agent_headers,
    apply_draft_async,
    create_draft_async,
    downgrade_db,
    insert_record_async,
    list_records_async,
    make_collection_async,
    open_pg_client,
    pg_settings,
    preview_draft_async,
    upgrade_db,
)
from sqlalchemy import text

from crm_core.db import create_sync_engine_for_url
from crm_core.services import migrations as migrations_service

pytestmark = pytest.mark.pg


def _sync_query(url: str, statement: str, params: dict[str, Any] | None = None) -> list[Any]:
    engine = create_sync_engine_for_url(url)
    try:
        with engine.connect() as connection:
            result = connection.execute(text(statement), params or {})
            return [tuple(row) for row in result.all()]
    finally:
        engine.dispose()


def _revision(url: str) -> str | None:
    rows = _sync_query(url, "SELECT version_num FROM alembic_version LIMIT 1")
    if not rows:
        return None
    return str(rows[0][0])


def _columns(url: str, table: str) -> set[str]:
    rows = _sync_query(
        url,
        "SELECT column_name FROM information_schema.columns WHERE table_name = :table",
        {"table": table},
    )
    return {str(row[0]) for row in rows}


@pytest.mark.asyncio
async def test_migrations_from_scratch_and_downgrade_one_step(pg_url: str) -> None:
    upgrade_db(pg_url)
    tables = {
        str(row[0])
        for row in _sync_query(
            pg_url,
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'",
        )
    }
    assert {
        "collections",
        "fields",
        "records",
        "drafts",
        "audit_log",
        "record_versions",
        "migration_jobs",
        "alembic_version",
    } <= tables
    assert _revision(pg_url) == "0026_views"
    assert "search_tsv" in _columns(pg_url, "records")

    downgrade_db(pg_url, "0006_background_migrations")
    assert _revision(pg_url) == "0006_background_migrations"
    assert "search_tsv" not in _columns(pg_url, "records")
    index_names = {
        str(row[0])
        for row in _sync_query(
            pg_url,
            "SELECT indexname FROM pg_indexes WHERE tablename = 'records'",
        )
    }
    assert "ix_records_search_tsv" not in index_names

    upgrade_db(pg_url)
    assert _revision(pg_url) == "0026_views"
    assert "search_tsv" in _columns(pg_url, "records")


@pytest.mark.asyncio
async def test_records_crud_soft_delete_and_purge(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, _app):
        await make_collection_async(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {"key": "amount", "label": "Сумма", "type": "number"},
                {"key": "status", "label": "Статус", "type": "text"},
            ],
        )
        created = await insert_record_async(
            client,
            "deals",
            {"title": "Сделка", "amount": 10, "status": "new"},
        )
        assert created.status_code == 201, created.text
        record_id = created.json()["id"]
        assert created.json()["data"] == {"title": "Сделка", "amount": 10, "status": "new"}

        fetched = await client.get(
            f"/api/collections/deals/records/{record_id}",
            headers=agent_headers(),
        )
        assert fetched.status_code == 200, fetched.text
        assert fetched.json()["data"]["title"] == "Сделка"

        patched = await client.patch(
            f"/api/collections/deals/records/{record_id}",
            json={"amount": 20},
            headers=agent_headers(),
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["data"] == {"title": "Сделка", "amount": 20, "status": "new"}

        listed = await list_records_async(client, "deals")
        assert listed["total"] == 1
        assert listed["items"][0]["id"] == record_id

        deleted = await client.delete(
            f"/api/collections/deals/records/{record_id}",
            headers=agent_headers(),
        )
        assert deleted.status_code == 204, deleted.text
        assert (await list_records_async(client, "deals"))["total"] == 0
        trash = await list_records_async(client, "deals", params={"trash": True})
        assert trash["total"] == 1
        assert trash["items"][0]["deleted_at"] is not None

        restored = await client.post(
            f"/api/collections/deals/records/{record_id}/restore",
            headers=agent_headers(),
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["data"]["amount"] == 20

        assert (
            await client.delete(
                f"/api/collections/deals/records/{record_id}",
                headers=agent_headers(),
            )
        ).status_code == 204
        unconfirmed = await client.delete(
            f"/api/collections/deals/records/{record_id}/purge",
            headers=agent_headers(),
        )
        assert unconfirmed.status_code == 409
        purged = await client.delete(
            f"/api/collections/deals/records/{record_id}/purge",
            params={"confirm": True},
            headers=agent_headers(),
        )
        assert purged.status_code == 204, purged.text
        assert (await list_records_async(client, "deals", params={"trash": True}))["total"] == 0
        rows = _sync_query(pg_url, "SELECT id FROM records WHERE id = :record_id", {"record_id": record_id})
        assert rows == []


@pytest.mark.asyncio
async def test_indexed_fields_use_expression_indexes(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, app):
        collection = await make_collection_async(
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
                {
                    "key": "amount",
                    "label": "Сумма",
                    "type": "number",
                    "config": {"indexed": True},
                },
                {"key": "note", "label": "Заметка", "type": "text"},
            ],
        )
        collection_id = collection["id"]
        title_index = f"ix_records_field_{collection_id}_title"
        amount_index = f"ix_records_field_{collection_id}_amount"
        assert (
            await insert_record_async(
                client,
                "deals",
                {"title": "B", "amount": 20, "note": "x"},
            )
        ).status_code == 201
        assert (
            await insert_record_async(
                client,
                "deals",
                {"title": "A", "amount": 10, "note": "y"},
            )
        ).status_code == 201
        filtered = await list_records_async(
            client,
            "deals",
            params={"filter": "amount:gte:15"},
        )
        assert [item["data"]["title"] for item in filtered["items"]] == ["B"]
        sorted_rows = await list_records_async(client, "deals", params={"sort": "title"})
        assert [item["data"]["title"] for item in sorted_rows["items"]] == ["A", "B"]

        async with app.state.ctx.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'records'"),
                )
            ).all()
            indexes = {str(row[0]): str(row[1]) for row in rows}
            assert title_index in indexes
            assert amount_index in indexes
            assert f"ix_records_field_{collection_id}_note" not in indexes
            assert "data ->> 'title'" in indexes[title_index]
            assert "numeric" in indexes[amount_index].lower()
            await connection.execute(text("SET enable_seqscan = off"))
            title_plan_rows = (
                await connection.execute(
                    text("EXPLAIN SELECT id FROM records WHERE (data ->> 'title') = 'A'"),
                )
            ).all()
            title_plan = "\n".join(str(row[0]) for row in title_plan_rows)
            assert title_index in title_plan
            amount_plan_rows = (
                await connection.execute(
                    text(
                        "EXPLAIN SELECT id FROM records "
                        "WHERE CAST(data ->> 'amount' AS NUMERIC) >= 15",
                    ),
                )
            ).all()
            amount_plan = "\n".join(str(row[0]) for row in amount_plan_rows)
            assert amount_index in amount_plan

        unindex = await create_draft_async(
            client,
            [
                {
                    "op": "update_field",
                    "slug": "deals",
                    "key": "title",
                    "config": {"indexed": False},
                },
            ],
        )
        unindex_preview = await preview_draft_async(client, unindex["id"])
        assert {
            "collection": "deals",
            "field": "title",
            "action": "drop",
        } in unindex_preview["preview"]["indexes"]
        unindexed = await apply_draft_async(client, unindex["id"])
        assert unindexed.status_code == 200, unindexed.text
        names = {
            str(row[0])
            for row in _sync_query(
                pg_url,
                "SELECT indexname FROM pg_indexes WHERE tablename = 'records'",
            )
        }
        assert title_index not in names
        assert amount_index in names

        reindex = await create_draft_async(
            client,
            [
                {
                    "op": "update_field",
                    "slug": "deals",
                    "key": "title",
                    "config": {"indexed": True},
                },
            ],
        )
        reindexed = await apply_draft_async(client, reindex["id"])
        assert reindexed.status_code == 200, reindexed.text
        names = {
            str(row[0])
            for row in _sync_query(
                pg_url,
                "SELECT indexname FROM pg_indexes WHERE tablename = 'records'",
            )
        }
        assert title_index in names

        rename = await create_draft_async(
            client,
            [{"op": "rename_field", "slug": "deals", "key": "title", "new_key": "name"}],
        )
        rename_preview = await preview_draft_async(client, rename["id"])
        assert {
            "collection": "deals",
            "field": "name",
            "action": "recreate",
        } in rename_preview["preview"]["indexes"]
        renamed = await apply_draft_async(client, rename["id"])
        assert renamed.status_code == 200, renamed.text
        names = {
            str(row[0])
            for row in _sync_query(
                pg_url,
                "SELECT indexname FROM pg_indexes WHERE tablename = 'records'",
            )
        }
        assert title_index not in names
        assert f"ix_records_field_{collection_id}_name" in names

        type_change = await create_draft_async(
            client,
            [{"op": "update_field", "slug": "deals", "key": "amount", "type": "text"}],
        )
        type_changed = await apply_draft_async(client, type_change["id"], confirm=True)
        assert type_changed.status_code == 200, type_changed.text
        names = {
            str(row[0])
            for row in _sync_query(
                pg_url,
                "SELECT indexname FROM pg_indexes WHERE tablename = 'records'",
            )
        }
        assert amount_index in names


@pytest.mark.asyncio
async def test_aggregations_on_postgres(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, _app):
        await make_collection_async(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {"key": "title", "label": "Название", "type": "text"},
                {"key": "status", "label": "Статус", "type": "text"},
                {"key": "amount", "label": "Сумма", "type": "number"},
            ],
        )
        for payload in [
            {"title": "Первая", "status": "new", "amount": 10},
            {"title": "Вторая", "status": "won", "amount": 20},
            {"title": "Третья", "status": "new", "amount": 30},
            {"title": "Четвёртая", "status": "won", "amount": 40},
        ]:
            response = await insert_record_async(client, "deals", payload)
            assert response.status_code == 201, response.text
        removed = await insert_record_async(
            client,
            "deals",
            {"title": "Удалённая", "status": "new", "amount": 50},
        )
        assert removed.status_code == 201
        assert (
            await client.delete(
                f"/api/collections/deals/records/{removed.json()['id']}",
                headers=agent_headers(),
            )
        ).status_code == 204

        response = await client.get(
            "/api/collections/deals/aggregate",
            params=[
                ("metric", "count"),
                ("metric", "sum:amount"),
                ("metric", "avg:amount"),
                ("metric", "min:amount"),
                ("metric", "max:amount"),
            ],
            headers=agent_headers(),
        )
        assert response.status_code == 200, response.text
        assert response.json()["metrics"] == {
            "count": 4,
            "sum:amount": 100,
            "avg:amount": 25.0,
            "min:amount": 10,
            "max:amount": 40,
        }
        grouped = await client.get(
            "/api/collections/deals/aggregate",
            params=[("metric", "count"), ("group_by", "status")],
            headers=agent_headers(),
        )
        assert grouped.status_code == 200, grouped.text
        assert {item["key"]: item["metrics"]["count"] for item in grouped.json()["groups"]} == {
            "new": 2,
            "won": 2,
        }
        filtered = await client.get(
            "/api/collections/deals/aggregate",
            params=[("metric", "count"), ("filter", "status:eq:won")],
            headers=agent_headers(),
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["metrics"]["count"] == 2


@pytest.mark.asyncio
async def test_cursor_pagination_on_postgres(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, _app):
        await make_collection_async(
            client,
            slug="deals",
            name="Сделки",
            fields=[{"key": "title", "label": "Название", "type": "text"}],
        )
        for title in ["A", "B", "C", "D", "E"]:
            response = await insert_record_async(client, "deals", {"title": title})
            assert response.status_code == 201, response.text

        first = await list_records_async(client, "deals", params={"limit": 2, "sort": "title"})
        assert [item["data"]["title"] for item in first["items"]] == ["A", "B"]
        assert first["total"] == 5
        assert first["next_cursor"] is not None
        second = await list_records_async(
            client,
            "deals",
            params={"limit": 2, "sort": "title", "cursor": first["next_cursor"]},
        )
        assert [item["data"]["title"] for item in second["items"]] == ["C", "D"]
        assert second["next_cursor"] is not None
        third = await list_records_async(
            client,
            "deals",
            params={"limit": 2, "sort": "title", "cursor": second["next_cursor"]},
        )
        assert [item["data"]["title"] for item in third["items"]] == ["E"]
        assert third["next_cursor"] is None
        invalid = await client.get(
            "/api/collections/deals/records",
            params={"cursor": "broken.cursor"},
            headers=agent_headers(),
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_relation_resolve_on_postgres(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, _app):
        await make_collection_async(
            client,
            slug="companies",
            name="Компании",
            fields=[
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {"key": "phone", "label": "Телефон", "type": "text"},
            ],
        )
        await make_collection_async(
            client,
            slug="tags",
            name="Теги",
            fields=[{"key": "name", "label": "Имя", "type": "text", "required": True}],
        )
        await make_collection_async(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {
                    "key": "company",
                    "label": "Компания",
                    "type": "ref",
                    "config": {"target": "companies", "on_delete": "set_null"},
                },
                {
                    "key": "tags",
                    "label": "Теги",
                    "type": "ref_many",
                    "config": {"target": "tags", "on_delete": "set_null"},
                },
                {
                    "key": "company_phone",
                    "label": "Телефон компании",
                    "type": "lookup",
                    "config": {"ref": "company", "field": "phone"},
                },
            ],
        )
        addition = await create_draft_async(
            client,
            [
                {
                    "op": "add_field",
                    "slug": "companies",
                    "key": "deal_count",
                    "label": "Число сделок",
                    "type": "rollup",
                    "config": {"function": "count", "ref": "company", "target": "deals"},
                },
            ],
        )
        applied = await apply_draft_async(client, addition["id"])
        assert applied.status_code == 200, applied.text
        company = await insert_record_async(
            client,
            "companies",
            {"title": "Компания", "phone": "+70000000000"},
        )
        assert company.status_code == 201, company.text
        tag = await insert_record_async(client, "tags", {"name": "Тег"})
        assert tag.status_code == 201, tag.text
        deal = await insert_record_async(
            client,
            "deals",
            {
                "title": "Сделка",
                "company": company.json()["id"],
                "tags": [tag.json()["id"]],
            },
        )
        assert deal.status_code == 201, deal.text

        response = await client.get(
            "/api/collections/deals/records",
            params={"include": ["company", "tags", "company_phone"]},
            headers=agent_headers(),
        )
        assert response.status_code == 200, response.text
        item = response.json()["items"][0]
        assert item["data"]["company_phone"] == "+70000000000"
        assert item["expanded"]["company"]["data"]["title"] == "Компания"
        assert item["expanded"]["company"]["data"]["deal_count"] == 1
        assert item["expanded"]["tags"][0]["data"]["name"] == "Тег"


@pytest.mark.asyncio
async def test_background_migration_on_postgres(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(
        tmp_path,
        pg_url,
        migration_inline_limit=1,
        migration_batch_size=2,
        migration_worker_enabled=False,
    )
    async with open_pg_client(settings) as (client, app):
        await make_collection_async(
            client,
            slug="deals",
            name="Сделки",
            fields=[{"key": "title", "label": "Название", "type": "text"}],
        )
        created: list[dict[str, Any]] = []
        for index in range(3):
            response = await insert_record_async(
                client,
                "deals",
                {"title": str((index + 1) * 10)},
            )
            assert response.status_code == 201, response.text
            created.append(response.json())
        draft = await create_draft_async(
            client,
            [{"op": "update_field", "slug": "deals", "key": "title", "type": "number"}],
        )
        preview = await preview_draft_async(client, draft["id"])
        warning = next(
            item
            for item in preview["preview"]["warnings"]
            if item["code"] == "FIELD_TYPE_CHANGE"
        )
        assert warning["records_with_values"] == 3
        applied = await apply_draft_async(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        migrations = applied.json()["result"]["migrations"]
        assert len(migrations) == 1
        assert migrations[0]["status"] == "pending"
        job_id = migrations[0]["id"]

        pending = await client.get("/api/migrations", headers=agent_headers())
        assert pending.status_code == 200, pending.text
        assert pending.json()["items"][0]["status"] == "pending"
        assert pending.json()["items"][0]["total"] == 3

        completed = await migrations_service.run_pending(app.state.ctx)
        assert len(completed) == 1
        assert completed[0]["status"] == "completed"
        assert completed[0]["processed"] == 3
        assert completed[0]["id"] == job_id

        after = await list_records_async(client, "deals")
        by_id = {item["id"]: item for item in after["items"]}
        for record in created:
            assert by_id[record["id"]]["data"]["title"] == int(record["data"]["title"])
            assert by_id[record["id"]]["schema_version"] == 2

        finished = await client.get(
            "/api/migrations",
            params={"status": "completed"},
            headers=agent_headers(),
        )
        assert finished.status_code == 200, finished.text
        assert finished.json()["total"] == 1
        assert finished.json()["items"][0]["finished_at"] is not None
        audits = await client.get(
            "/api/audit",
            params={"operation": "migration.complete"},
            headers=agent_headers(),
        )
        assert audits.status_code == 200, audits.text
        assert audits.json()["total"] >= 1


@pytest.mark.asyncio
async def test_search_tsv_on_postgres(pg_url: str, tmp_path: Path) -> None:
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, migration_worker_enabled=False)
    async with open_pg_client(settings) as (client, app):
        await make_collection_async(
            client,
            slug="articles",
            name="Статьи",
            fields=[
                {"key": "title", "label": "Заголовок", "type": "text"},
                {"key": "body", "label": "Текст", "type": "text"},
            ],
        )
        created = await insert_record_async(
            client,
            "articles",
            {"title": "Красная машина", "body": "быстрый автомобиль"},
        )
        assert created.status_code == 201, created.text
        record_id = created.json()["id"]
        found = await list_records_async(client, "articles", params={"q": "машина"})
        assert [item["id"] for item in found["items"]] == [record_id]
        async with app.state.ctx.engine.connect() as connection:
            document = await connection.scalar(
                text("SELECT search_tsv::text FROM records WHERE id = :record_id"),
                {"record_id": record_id},
            )
            assert document is not None and "машин" in str(document)
        patched = await client.patch(
            f"/api/collections/articles/records/{record_id}",
            json={"title": "Новый текст про кошку"},
            headers=agent_headers(),
        )
        assert patched.status_code == 200, patched.text
        updated = await list_records_async(client, "articles", params={"q": "кошку"})
        assert [item["id"] for item in updated["items"]] == [record_id]
        stale = await list_records_async(client, "articles", params={"q": "машина"})
        assert stale["total"] == 0
