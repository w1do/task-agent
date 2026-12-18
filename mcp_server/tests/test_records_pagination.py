from __future__ import annotations

import pytest
from helpers import error_code

pytestmark = pytest.mark.anyio

FIELDS = [
    {"key": "title", "label": "Название", "type": "text"},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


async def _prepare(stack) -> list[int]:
    created = await stack.call(
        "create_collection",
        {"slug": "deals", "name": "Сделки", "fields": FIELDS},
    )
    await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})
    ids: list[int] = []
    for index in range(5):
        record = await stack.call(
            "create_record",
            {"slug": "deals", "data": {"title": f"T{index}", "amount": (index + 1) * 10}},
        )
        ids.append(int(record["id"]))
    return ids


async def test_mcp_list_records_cursor_pagination(stack) -> None:
    ids = await _prepare(stack)
    first = await stack.call(
        "list_records",
        {"slug": "deals", "limit": 2, "sort": "amount"},
    )
    assert [item["id"] for item in first["items"]] == ids[:2]
    assert first["next_cursor"]
    collected = [item["id"] for item in first["items"]]
    cursor = first["next_cursor"]
    while cursor:
        page = await stack.call(
            "list_records",
            {"slug": "deals", "limit": 2, "sort": "amount", "cursor": cursor},
        )
        collected.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
    assert collected == ids

    is_error, text = await stack.call_raw(
        "list_records",
        {"slug": "deals", "cursor": "broken"},
    )
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"


async def test_mcp_aggregate_records_tool(stack) -> None:
    await _prepare(stack)
    result = await stack.call(
        "aggregate_records",
        {
            "slug": "deals",
            "metrics": ["count", "sum:amount"],
            "group_by": "title",
        },
    )
    assert result["metrics"] == {"count": 5, "sum:amount": 150}
    assert len(result["groups"]) == 5
    filtered = await stack.call(
        "aggregate_records",
        {
            "slug": "deals",
            "metrics": ["max:amount"],
            "filters": ["amount:gte:30"],
        },
    )
    assert filtered["metrics"] == {"max:amount": 50}


async def test_mcp_list_migrations_tool(stack) -> None:
    result = await stack.call("list_migrations", {})
    assert result["total"] == 0
    assert result["items"] == []
