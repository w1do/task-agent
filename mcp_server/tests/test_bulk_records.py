from __future__ import annotations

import pytest
from helpers import error_code, open_stack

pytestmark = pytest.mark.anyio


async def _prepare(stack) -> None:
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


async def test_bulk_create_atomic_and_partial(stack) -> None:
    await _prepare(stack)
    atomic = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [
                {"title": "A", "amount": 1},
                {"title": "B", "amount": 2},
            ],
            "mode": "atomic",
        },
    )
    assert atomic["mode"] == "atomic"
    assert atomic["total"] == 2
    assert atomic["succeeded"] == 2
    assert atomic["failed"] == 0
    assert [item["record"]["data"]["title"] for item in atomic["results"]] == ["A", "B"]
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 2

    is_error, text = await stack.call_raw(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "C"}, {"title": ""}],
            "mode": "atomic",
        },
    )
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 2

    partial = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "D"}, {"title": ""}],
            "mode": "partial",
        },
    )
    assert partial["succeeded"] == 1
    assert partial["failed"] == 1
    assert partial["results"][0]["ok"] is True
    assert partial["results"][1]["ok"] is False
    assert partial["results"][1]["error"]["code"] == "VALIDATION_ERROR"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 3


async def test_bulk_update_atomic_and_partial(stack) -> None:
    await _prepare(stack)
    first = await stack.call("create_record", {"slug": "deals", "data": {"title": "A"}})
    second = await stack.call("create_record", {"slug": "deals", "data": {"title": "B"}})
    updated = await stack.call(
        "bulk_update_records",
        {
            "slug": "deals",
            "items": [
                {"id": first["id"], "data": {"title": "A1"}},
                {"id": second["id"], "data": {"title": "B1"}},
            ],
            "mode": "atomic",
        },
    )
    assert updated["succeeded"] == 2
    assert [item["record"]["data"]["title"] for item in updated["results"]] == ["A1", "B1"]

    is_error, text = await stack.call_raw(
        "bulk_update_records",
        {
            "slug": "deals",
            "items": [
                {"id": first["id"], "data": {"title": "A2"}},
                {"id": second["id"], "data": {"unknown": 1}},
            ],
            "mode": "atomic",
        },
    )
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"
    fetched = await stack.call("get_record", {"slug": "deals", "record_id": first["id"]})
    assert fetched["data"]["title"] == "A1"

    partial = await stack.call(
        "bulk_update_records",
        {
            "slug": "deals",
            "records": [
                {"record_id": first["id"], "data": {"title": "A3"}},
                {"record_id": second["id"], "data": {"unknown": 1}},
            ],
            "mode": "partial",
        },
    )
    assert partial["succeeded"] == 1
    assert partial["failed"] == 1
    fetched = await stack.call("get_record", {"slug": "deals", "record_id": first["id"]})
    assert fetched["data"]["title"] == "A3"
    fetched = await stack.call("get_record", {"slug": "deals", "record_id": second["id"]})
    assert fetched["data"]["title"] == "B1"


async def test_bulk_delete_atomic_and_partial(stack) -> None:
    await _prepare(stack)
    ids = [
        int((await stack.call("create_record", {"slug": "deals", "data": {"title": f"T{i}"}}))["id"])
        for i in range(3)
    ]
    is_error, text = await stack.call_raw(
        "bulk_delete_records",
        {
            "slug": "deals",
            "record_ids": [ids[0], 999999],
            "mode": "atomic",
        },
    )
    assert is_error is True
    assert error_code(text) == "NOT_FOUND"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 3

    partial = await stack.call(
        "bulk_delete_records",
        {
            "slug": "deals",
            "record_ids": [ids[0], 999999],
            "mode": "partial",
        },
    )
    assert partial["succeeded"] == 1
    assert partial["failed"] == 1
    assert partial["results"][0]["ok"] is True
    assert partial["results"][1]["error"]["code"] == "NOT_FOUND"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 2

    deleted = await stack.call(
        "bulk_delete_records",
        {"slug": "deals", "ids": [ids[1], ids[2]], "mode": "atomic"},
    )
    assert deleted["succeeded"] == 2
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 0


async def test_bulk_limit_comes_from_core_settings(tmp_path) -> None:
    async with open_stack(tmp_path, core_extra={"bulk_max_records": 2}) as stack:
        await _prepare(stack)
        is_error, text = await stack.call_raw(
            "bulk_create_records",
            {
                "slug": "deals",
                "records": [{"title": "A"}, {"title": "B"}, {"title": "C"}],
                "mode": "atomic",
            },
        )
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"


async def test_bulk_idempotency(stack) -> None:
    await _prepare(stack)
    first = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "A"}, {"title": "B"}],
            "mode": "atomic",
            "idempotency_key": "bulk-1",
        },
    )
    second = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "A"}, {"title": "B"}],
            "mode": "atomic",
            "idempotency_key": "bulk-1",
        },
    )
    first_ids = [item["record"]["id"] for item in first["results"]]
    second_ids = [item["record"]["id"] for item in second["results"]]
    assert first_ids == second_ids
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 2
    is_error, text = await stack.call_raw(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "C"}],
            "mode": "atomic",
            "idempotency_key": "bulk-1",
        },
    )
    assert is_error is True
    assert error_code(text) == "IDEMPOTENCY_CONFLICT"
