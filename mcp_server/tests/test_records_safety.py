from __future__ import annotations

import pytest
from helpers import error_code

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


async def test_delete_requires_confirmation(stack) -> None:
    await _prepare(stack)
    record = await stack.call("create_record", {"slug": "deals", "data": {"title": "Сделка"}})
    is_error, text = await stack.call_raw(
        "delete_record",
        {"slug": "deals", "record_id": record["id"]},
    )
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 1
    deleted = await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record["id"], "confirm": True},
    )
    assert deleted["deleted"] is True
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 0
    assert (await stack.call("list_trash", {"slug": "deals"}))["total"] == 1


async def test_create_record_idempotency(stack) -> None:
    await _prepare(stack)
    first = await stack.call(
        "create_record",
        {
            "slug": "deals",
            "data": {"title": "Сделка", "amount": 10},
            "idempotency_key": "create-1",
        },
    )
    second = await stack.call(
        "create_record",
        {
            "slug": "deals",
            "data": {"title": "Сделка", "amount": 10},
            "idempotency_key": "create-1",
        },
    )
    assert second["id"] == first["id"]
    listed = await stack.call("list_records", {"slug": "deals"})
    assert listed["total"] == 1
    audit = await stack.call("get_audit_log", {"operation": "record.create"})
    assert audit["total"] == 1

    is_error, text = await stack.call_raw(
        "create_record",
        {
            "slug": "deals",
            "data": {"title": "Другая", "amount": 5},
            "idempotency_key": "create-1",
        },
    )
    assert is_error is True
    assert error_code(text) == "IDEMPOTENCY_CONFLICT"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 1
    failures = await stack.call(
        "get_audit_log",
        {"operation": "record.create", "result": "failure"},
    )
    assert failures["total"] == 1


async def test_update_record_idempotency(stack) -> None:
    await _prepare(stack)
    record = await stack.call("create_record", {"slug": "deals", "data": {"title": "Старая"}})
    first = await stack.call(
        "update_record",
        {
            "slug": "deals",
            "record_id": record["id"],
            "data": {"title": "Новая"},
            "idempotency_key": "update-1",
        },
    )
    second = await stack.call(
        "update_record",
        {
            "slug": "deals",
            "record_id": record["id"],
            "data": {"title": "Новая"},
            "idempotency_key": "update-1",
        },
    )
    assert second["id"] == first["id"]
    assert second["data"]["title"] == "Новая"
    versions = await stack.call(
        "record_versions",
        {"slug": "deals", "record_id": record["id"]},
    )
    assert versions["current_version"] == 2
    is_error, text = await stack.call_raw(
        "update_record",
        {
            "slug": "deals",
            "record_id": record["id"],
            "data": {"title": "Другая"},
            "idempotency_key": "update-1",
        },
    )
    assert is_error is True
    assert error_code(text) == "IDEMPOTENCY_CONFLICT"
    fetched = await stack.call("get_record", {"slug": "deals", "record_id": record["id"]})
    assert fetched["data"]["title"] == "Новая"
    assert fetched["data"]["title"] != "Другая"


async def test_destructive_record_operations_require_confirmation(stack) -> None:
    await _prepare(stack)
    record = await stack.call("create_record", {"slug": "deals", "data": {"title": "Сделка"}})
    await stack.call(
        "update_record",
        {"slug": "deals", "record_id": record["id"], "data": {"title": "Новая"}},
    )
    is_error, text = await stack.call_raw(
        "rollback_record_version",
        {"slug": "deals", "record_id": record["id"], "version": 1},
    )
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"
    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record["id"], "confirm": True},
    )
    is_error, text = await stack.call_raw(
        "purge_record",
        {"slug": "deals", "record_id": record["id"]},
    )
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"
    assert (await stack.call("list_trash", {"slug": "deals"}))["total"] == 1
