from __future__ import annotations

from typing import Any

import pytest
from helpers import error_code

pytestmark = pytest.mark.anyio

LIST_TOOLS = {
    "list_collections",
    "list_records",
    "list_trash",
    "list_drafts",
    "list_versions",
    "record_versions",
    "list_users",
    "list_migrations",
    "get_audit_log",
    "backup_list",
    "search_records",
    "list_views",
}


async def test_tool_schemas_use_cursor_without_offset(stack) -> None:
    listed = await stack.session.list_tools()
    tools = {tool.name: tool for tool in listed.tools}
    for name, tool in tools.items():
        properties = tool.inputSchema.get("properties", {})
        assert "offset" not in properties, name
    for name in LIST_TOOLS:
        properties = tools[name].inputSchema.get("properties", {})
        assert "cursor" in properties, name
        assert "limit" in properties, name


async def _walk(
    stack,
    name: str,
    arguments: dict[str, Any],
    *,
    key: str,
    limit: int,
) -> list[Any]:
    collected: list[Any] = []
    cursor: str | None = None
    pages = 0
    while True:
        page_arguments = dict(arguments)
        page_arguments["limit"] = limit
        if cursor:
            page_arguments["cursor"] = cursor
        page = await stack.call(name, page_arguments)
        assert page["limit"] == limit
        collected.extend(item[key] for item in page["items"])
        cursor = page["next_cursor"]
        pages += 1
        assert pages < 50
        if cursor is None:
            return collected


async def _prepare(stack) -> int:
    created = await stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {"key": "amount", "label": "Сумма", "type": "number"},
            ],
        },
    )
    await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})
    draft = await stack.call(
        "create_draft",
        {"operations": [{"op": "create_collection", "slug": "clients", "name": "Клиенты"}]},
    )
    applied = await stack.call("apply_draft", {"draft_id": draft["draft"]["id"]})
    assert applied["applied"] is True
    record_id = None
    for index in range(5):
        record = await stack.call(
            "create_record",
            {"slug": "deals", "data": {"title": f"Кот {index}", "amount": index + 1}},
        )
        if record_id is None:
            record_id = int(record["id"])
    assert record_id is not None
    await stack.call(
        "update_record",
        {"slug": "deals", "record_id": record_id, "data": {"amount": 99}},
    )
    return record_id


async def test_lists_paginate_with_cursor_across_pages(stack) -> None:
    record_id = await _prepare(stack)
    for _ in range(3):
        await stack.call(
            "create_draft",
            {"operations": [{"op": "set_view", "slug": "deals", "view": {"kind": "table"}}]},
        )
    await stack.call("create_user", {"email": "a@example.com", "password": "password123"})
    await stack.call("create_user", {"email": "b@example.com", "password": "password123"})
    await stack.call("backup_create")
    await stack.call("backup_create")

    collections = await _walk(
        stack,
        "list_collections",
        {},
        key="slug",
        limit=1,
    )
    assert collections == ["clients", "deals"] or set(collections) == {"clients", "deals"}

    draft_ids = await _walk(stack, "list_drafts", {}, key="id", limit=2)
    assert len(draft_ids) >= 4
    assert len(set(draft_ids)) == len(draft_ids)

    versions = await _walk(
        stack,
        "list_versions",
        {"slug": "deals"},
        key="version",
        limit=1,
    )
    assert versions == [1]

    record_versions = await _walk(
        stack,
        "record_versions",
        {"slug": "deals", "record_id": record_id},
        key="version",
        limit=1,
    )
    assert set(record_versions) == {1, 2}

    users = await _walk(stack, "list_users", {}, key="email", limit=2)
    assert {"admin@example.com", "a@example.com", "b@example.com"} <= set(users)

    backups = await _walk(stack, "backup_list", {}, key="id", limit=1)
    assert len(backups) == 2

    audit_ids = await _walk(stack, "get_audit_log", {"operation": "record.create"}, key="id", limit=2)
    assert len(audit_ids) == 5

    search_ids = await _walk(
        stack,
        "search_records",
        {"query": "кот"},
        key="id",
        limit=2,
    )
    assert len(search_ids) == 5
    assert len(set(search_ids)) == 5

    records = await _walk(
        stack,
        "list_records",
        {"slug": "deals", "sort": "amount"},
        key="id",
        limit=2,
    )
    assert len(records) == 5
    assert len(set(records)) == 5

    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    trash_ids = await _walk(
        stack,
        "list_trash",
        {"slug": "deals"},
        key="id",
        limit=1,
    )
    assert trash_ids == [record_id]

    migrations = await stack.call("list_migrations", {"limit": 2})
    assert migrations["next_cursor"] is None


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("list_collections", {}),
        ("list_drafts", {}),
        ("list_users", {}),
        ("backup_list", {}),
        ("get_audit_log", {}),
        ("list_migrations", {}),
    ],
)
async def test_invalid_cursor_is_rejected(stack, name, arguments) -> None:
    is_error, text = await stack.call_raw(name, {**arguments, "cursor": "broken"})
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"
