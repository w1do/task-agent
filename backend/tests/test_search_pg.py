from __future__ import annotations

from pathlib import Path

import pytest
from pg_helpers import (
    agent_headers,
    insert_record_async,
    list_records_async,
    make_collection_async,
    open_pg_client,
    pg_settings,
    upgrade_db,
)
from sqlalchemy import text

from crm_core.db import create_sync_engine_for_url

pytestmark = pytest.mark.pg


def _generation_expression(url: str) -> str:
    engine = create_sync_engine_for_url(url)
    try:
        with engine.connect() as connection:
            value = connection.execute(
                text(
                    "SELECT generation_expression FROM information_schema.columns "
                    "WHERE table_name = 'records' AND column_name = 'search_tsv'",
                ),
            ).scalar_one()
            return str(value)
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_migration_creates_generated_search_tsv_and_gin(
    pg_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRM_SEARCH_CONFIG", "russian")
    upgrade_db(pg_url)
    engine = create_sync_engine_for_url(pg_url)
    try:
        with engine.connect() as connection:
            column = connection.execute(
                text(
                    "SELECT data_type, is_generated FROM information_schema.columns "
                    "WHERE table_name = 'records' AND column_name = 'search_tsv'",
                ),
            ).one()
            index = connection.execute(
                text(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE tablename = 'records' AND indexname = 'ix_records_search_tsv'",
                ),
            ).scalar_one()
    finally:
        engine.dispose()
    assert column[0] == "tsvector"
    assert column[1] == "ALWAYS"
    assert "'russian'" in _generation_expression(pg_url)
    assert "USING gin" in str(index)


@pytest.mark.asyncio
async def test_search_uses_search_tsv_and_updates_after_change(
    pg_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRM_SEARCH_CONFIG", "russian")
    upgrade_db(pg_url)
    settings = pg_settings(tmp_path, pg_url, search_config="russian")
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
        first = await insert_record_async(
            client,
            "articles",
            {"title": "Красная машина", "body": "быстрый автомобиль"},
        )
        assert first.status_code == 201, first.text
        first_id = first.json()["id"]
        second = await insert_record_async(
            client,
            "articles",
            {"title": "Синий велосипед", "body": "лёгкая рама"},
        )
        assert second.status_code == 201, second.text
        second_id = second.json()["id"]

        found = await list_records_async(client, "articles", params={"q": "машина"})
        assert [item["id"] for item in found["items"]] == [first_id]
        stemmed = await list_records_async(client, "articles", params={"q": "машины"})
        assert [item["id"] for item in stemmed["items"]] == [first_id]
        bike = await list_records_async(client, "articles", params={"q": "велосипед"})
        assert [item["id"] for item in bike["items"]] == [second_id]
        missing = await list_records_async(client, "articles", params={"q": "отсутствует"})
        assert missing["total"] == 0

        async with app.state.ctx.engine.connect() as connection:
            document = await connection.scalar(
                text("SELECT search_tsv::text FROM records WHERE id = :record_id"),
                {"record_id": first_id},
            )
            assert document is not None and "машин" in str(document)
            await connection.execute(text("SET enable_seqscan = off"))
            plan_rows = (
                await connection.execute(
                    text(
                        "EXPLAIN SELECT id FROM records "
                        "WHERE search_tsv @@ websearch_to_tsquery('russian', :query)",
                    ),
                    {"query": "машина"},
                )
            ).all()
            plan = "\n".join(str(row[0]) for row in plan_rows)
            assert "ix_records_search_tsv" in plan

        patched = await client.patch(
            f"/api/collections/articles/records/{first_id}",
            json={"title": "Новый текст про кошку"},
            headers=agent_headers(),
        )
        assert patched.status_code == 200, patched.text
        updated = await list_records_async(client, "articles", params={"q": "кошку"})
        assert [item["id"] for item in updated["items"]] == [first_id]
        stale = await list_records_async(client, "articles", params={"q": "машина"})
        assert stale["total"] == 0


@pytest.mark.asyncio
async def test_search_config_is_taken_from_settings(
    pg_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRM_SEARCH_CONFIG", "simple")
    upgrade_db(pg_url)
    assert "'simple'" in _generation_expression(pg_url)
    settings = pg_settings(tmp_path, pg_url, search_config="simple")
    async with open_pg_client(settings) as (client, _app):
        await make_collection_async(
            client,
            slug="notes",
            name="Заметки",
            fields=[{"key": "title", "label": "Заголовок", "type": "text"}],
        )
        created = await insert_record_async(
            client,
            "notes",
            {"title": "Running machines"},
        )
        assert created.status_code == 201, created.text
        found = await list_records_async(client, "notes", params={"q": "machines"})
        assert [item["id"] for item in found["items"]] == [created.json()["id"]]
