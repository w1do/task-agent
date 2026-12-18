from __future__ import annotations

from helpers import (
    apply_draft,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    preview_draft,
    run_async,
)
from sqlalchemy import JSON, Column, Index, Integer, MetaData, Table, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import selectinload
from sqlalchemy.schema import CreateIndex

from crm_core.models import Collection
from crm_core.services import record_indexes
from crm_core.services import records as records_service

INDEXED_FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "config": {"indexed": True}},
    {"key": "amount", "label": "Сумма", "type": "number", "config": {"indexed": True}},
    {"key": "note", "label": "Заметка", "type": "text"},
]


def _record_indexes(client) -> dict[str, str]:
    ctx = client.app.state.ctx

    async def _load() -> dict[str, str]:
        async with ctx.session_factory() as session:
            rows = (await session.execute(
                text(
                    "SELECT name, sql FROM sqlite_master "
                    "WHERE type = 'index' AND tbl_name = 'records'",
                ),
            )).all()
        return {str(name): str(sql or "") for name, sql in rows}

    return run_async(_load())


def test_indexed_field_creates_index_and_preview_shows_it(client):
    draft = create_draft(
        client,
        [
            {
                "op": "create_collection",
                "slug": "deals",
                "name": "Сделки",
                "fields": INDEXED_FIELDS,
            },
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert {"collection": "deals", "field": "title", "action": "create"} in preview["indexes"]
    assert {"collection": "deals", "field": "amount", "action": "create"} in preview["indexes"]
    assert apply_draft(client, draft["id"]).status_code == 200

    collection = collection_schema(client, "deals")
    indexed = _record_indexes(client)
    title_index = f"ix_records_field_{collection['id']}_title"
    amount_index = f"ix_records_field_{collection['id']}_amount"
    assert title_index in indexed
    assert amount_index in indexed
    assert "json_extract" in indexed[title_index]
    assert '$."title"' in indexed[title_index]
    assert f"ix_records_field_{collection['id']}_note" not in indexed

    assert insert_record(client, "deals", {"title": "B", "amount": 20}).status_code == 201
    assert insert_record(client, "deals", {"title": "A", "amount": 10}).status_code == 201
    filtered = list_records(client, "deals", params={"filter": "amount:gte:15"})
    assert [item["data"]["title"] for item in filtered["items"]] == ["B"]
    sorted_rows = list_records(client, "deals", params={"sort": "title"})
    assert [item["data"]["title"] for item in sorted_rows["items"]] == ["A", "B"]

    ctx = client.app.state.ctx

    async def _compiled() -> str:
        async with ctx.session_factory() as session:
            collection_row = await session.get(
                Collection,
                collection["id"],
                options=[selectinload(Collection.fields)],
            )
            assert collection_row is not None
            fields = {field.key: field for field in collection_row.fields}
            condition = records_service._filter_condition(
                session,
                ctx.registry,
                fields,
                "amount:gte:15",
            )
            return str(select(condition).compile(dialect=ctx.engine.dialect))

    compiled = run_async(_compiled())
    assert "json_extract" in compiled
    assert "CAST" not in compiled


def test_unindex_remove_rename_and_type_change_sync_indexes(client):
    make_collection(client, slug="deals", name="Сделки", fields=INDEXED_FIELDS)
    collection_id = collection_schema(client, "deals")["id"]
    title_index = f"ix_records_field_{collection_id}_title"
    amount_index = f"ix_records_field_{collection_id}_amount"

    unindex = create_draft(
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
    preview = preview_draft(client, unindex["id"])["preview"]
    assert {"collection": "deals", "field": "title", "action": "drop"} in preview["indexes"]
    assert apply_draft(client, unindex["id"]).status_code == 200
    assert title_index not in _record_indexes(client)
    assert amount_index in _record_indexes(client)

    reindex = create_draft(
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
    assert apply_draft(client, reindex["id"]).status_code == 200
    assert title_index in _record_indexes(client)

    rename = create_draft(
        client,
        [{"op": "rename_field", "slug": "deals", "key": "title", "new_key": "name"}],
    )
    preview = preview_draft(client, rename["id"])["preview"]
    assert {"collection": "deals", "field": "name", "action": "recreate"} in preview["indexes"]
    assert apply_draft(client, rename["id"]).status_code == 200
    indexes = _record_indexes(client)
    assert title_index not in indexes
    assert f"ix_records_field_{collection_id}_name" in indexes

    type_change = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "text"}],
    )
    preview = preview_draft(client, type_change["id"])["preview"]
    assert {"collection": "deals", "field": "amount", "action": "recreate"} in preview["indexes"]
    assert apply_draft(client, type_change["id"], confirm=True).status_code == 200
    assert amount_index in _record_indexes(client)

    remove = create_draft(
        client,
        [{"op": "remove_field", "slug": "deals", "key": "amount"}],
    )
    preview = preview_draft(client, remove["id"])["preview"]
    assert {"collection": "deals", "field": "amount", "action": "drop"} in preview["indexes"]
    assert apply_draft(client, remove["id"], confirm=True).status_code == 200
    assert amount_index not in _record_indexes(client)

    delete = create_draft(client, [{"op": "delete_collection", "slug": "deals"}])
    assert apply_draft(client, delete["id"], confirm=True).status_code == 200
    assert f"ix_records_field_{collection_id}_name" not in _record_indexes(client)


def test_postgresql_index_ddl_uses_expression_and_type_cast(client):
    table = Table(
        "records",
        MetaData(),
        Column("id", Integer),
        Column("data", JSON().with_variant(JSONB(), "postgresql")),
    )
    text_expression = record_indexes.json_value_expression(
        "postgresql",
        "title",
        numeric=False,
        indexed=True,
        column=table.c.data,
    )
    text_ddl = str(
        CreateIndex(Index("ix_text", text_expression)).compile(
            dialect=postgresql.dialect(),
        ),
    )
    assert text_ddl == "CREATE INDEX ix_text ON records ((data ->> 'title'))"

    numeric_expression = record_indexes.json_value_expression(
        "postgresql",
        "amount",
        numeric=True,
        indexed=True,
        column=table.c.data,
    )
    numeric_ddl = str(
        CreateIndex(Index("ix_numeric", numeric_expression)).compile(
            dialect=postgresql.dialect(),
        ),
    )
    assert numeric_ddl == (
        "CREATE INDEX ix_numeric ON records (CAST(data ->> 'amount' AS NUMERIC))"
    )
