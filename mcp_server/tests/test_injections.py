from __future__ import annotations

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio

INJECTION_VALUES = [
    "x' OR '1'='1",
    "x'; DROP TABLE records; --",
    'x" OR 1=1 --',
    "x%27%20OR%201=1",
]


async def _tables(stack) -> set[str]:
    async with stack.core_app.state.ctx.session_factory() as session:
        rows = (await session.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'"),
        )).scalars()
        return {str(name) for name in rows}


async def _prepare(stack) -> None:
    draft = await stack.call(
        "create_draft",
        {
            "operations": [
                {
                    "op": "create_collection",
                    "slug": "deals",
                    "name": "Сделки",
                    "fields": [
                        {"key": "title", "label": "Название", "type": "text", "required": True},
                        {"key": "amount", "label": "Сумма", "type": "number"},
                    ],
                },
            ],
        },
    )
    await stack.call("apply_draft", {"draft_id": draft["draft"]["id"]})


async def test_mcp_schema_and_record_values_do_not_execute_sql(stack):
    tables = await _tables(stack)
    malicious_slugs = [
        "deals'; DROP TABLE records; --",
        "../drafts",
        "deals/../../admin",
        "' OR 1=1 --",
    ]
    for slug in malicious_slugs:
        payload = await stack.call(
            "create_collection",
            {"slug": slug, "name": "Опасная", "fields": []},
        )
        assert payload["draft"]["status"] == "invalid" or payload["preview"]["classification"] == "invalid"

    bad_operations = [
        {
            "op": "create_collection",
            "slug": "safe",
            "name": "Безопасная",
            "fields": [
                {"key": "title; DROP TABLE records", "label": "Название", "type": "text"},
            ],
        },
        {
            "op": "create_collection",
            "slug": "safe",
            "name": "Безопасная",
            "fields": [
                {
                    "key": "total",
                    "label": "Итого",
                    "type": "text",
                    "config": {"computed": "title; DROP TABLE records"},
                },
            ],
        },
        {
            "op": "create_collection",
            "slug": "safe",
            "name": "Безопасная",
            "fields": [
                {
                    "key": "search",
                    "label": "Поиск",
                    "type": "text",
                    "config": {"indexed": "title; DROP TABLE records"},
                },
            ],
        },
    ]
    for operation in bad_operations:
        payload = await stack.call("create_draft", {"operations": [operation]})
        errors = payload["draft"].get("errors") or []
        preview_errors = (payload.get("preview") or {}).get("errors") or []
        assert errors or preview_errors or payload["draft"]["status"] == "invalid"

    assert await _tables(stack) == tables

    await _prepare(stack)
    for value in INJECTION_VALUES:
        created = await stack.call(
            "create_record",
            {"slug": "deals", "data": {"title": value, "amount": 1}},
        )
        assert created["data"]["title"] == value
        listed = await stack.call(
            "list_records",
            {"slug": "deals", "filters": [f"title:eq:{value}"]},
        )
        assert listed["total"] >= 1
        zero = await stack.call(
            "list_records",
            {"slug": "deals", "filters": [f"title:contains:zzz{value}"]},
        )
        assert zero["total"] == 0
    assert await _tables(stack) == tables


async def test_mcp_query_parameters_are_validated(stack):
    await _prepare(stack)
    for value in INJECTION_VALUES:
        listed = await stack.call("list_records", {"slug": "deals", "q": value})
        assert listed["total"] == 0
        aggregate = await stack.call("aggregate_records", {"slug": "deals", "q": value})
        assert aggregate["metrics"]["count"] == 0
    bad_calls = [
        ("list_records", {"slug": "deals", "filters": ["title; DROP TABLE records:eq:1"]}),
        ("list_records", {"slug": "deals", "filters": ["missing:eq:1"]}),
        ("list_records", {"slug": "deals", "sort": "title; DROP TABLE records"}),
        ("list_records", {"slug": "deals", "cursor": "x' OR '1'='1"}),
        ("list_records", {"slug": "../drafts"}),
        ("list_records", {"slug": "deals/../drafts"}),
        ("aggregate_records", {"slug": "deals", "group_by": "title; DROP TABLE records"}),
        ("aggregate_records", {"slug": "deals", "bucket": "day; DROP TABLE records"}),
        ("aggregate_records", {"slug": "deals", "metrics": ["sum:amount; DROP TABLE records"]}),
        ("get_collection_schema", {"slug": "../drafts"}),
    ]
    tables = await _tables(stack)
    for name, arguments in bad_calls:
        is_error, text_output = await stack.call_raw(name, arguments)
        assert is_error, (name, arguments, text_output)
    assert await _tables(stack) == tables


async def test_mcp_bulk_and_update_do_not_execute_injected_payloads(stack):
    await _prepare(stack)
    tables = await _tables(stack)
    for value in INJECTION_VALUES:
        created = await stack.call(
            "create_record",
            {"slug": "deals", "data": {"title": value, "amount": 5}},
        )
        updated = await stack.call(
            "update_record",
            {"slug": "deals", "record_id": created["id"], "data": {"title": value}},
        )
        assert updated["data"]["title"] == value
    failed = await stack.call_raw(
        "create_record",
        {"slug": "deals", "data": {"title; DROP TABLE records": "x"}},
    )
    assert failed[0] is True
    assert await _tables(stack) == tables
