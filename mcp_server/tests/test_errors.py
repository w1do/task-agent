from __future__ import annotations

import crm_core.api.meta as core_meta
import pytest
from helpers import (
    Stack,
    error_payload,
    exploding_transport,
    make_mcp_settings,
    open_http_client,
)
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


async def _create_deals(stack: Stack) -> None:
    draft = (
        await stack.call(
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
                    {"op": "upsert_menu_item", "label": "Сделки", "collection": "deals"},
                ],
            },
        )
    )["draft"]
    await stack.call("apply_draft", {"draft_id": draft["id"]})


async def test_destructive_change_requires_confirmation(stack):
    await _create_deals(stack)

    prepared = await stack.call("remove_field", {"slug": "deals", "key": "amount"})
    assert prepared["applied"] is False
    assert prepared["preview"]["classification"] == "destructive"
    assert "confirm_destructive" in prepared["message"]
    draft_id = prepared["draft"]["id"]

    is_error, text = await stack.call_raw("apply_draft", {"draft_id": draft_id})
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert payload["error"]["message"]
    assert "warnings" in payload["error"]["details"]
    assert "diff" in payload["error"]["details"]

    schema = await stack.call("get_collection_schema", {"slug": "deals"})
    assert "amount" in {field["key"] for field in schema["fields"]}

    applied = await stack.call("apply_draft", {"draft_id": draft_id, "confirm_destructive": True})
    assert applied["applied"] is True
    schema = await stack.call("get_collection_schema", {"slug": "deals"})
    assert "amount" not in {field["key"] for field in schema["fields"]}


async def test_remove_field_clears_values_and_rollback_restores_them(stack):
    draft = (
        await stack.call(
            "create_draft",
            {
                "operations": [
                    {
                        "op": "create_collection",
                        "slug": "deals",
                        "name": "Сделки",
                        "fields": [
                            {"key": "title", "label": "Название", "type": "text", "required": True},
                            {"key": "comment", "label": "Комментарий", "type": "text"},
                        ],
                    },
                ],
            },
        )
    )["draft"]
    await stack.call("apply_draft", {"draft_id": draft["id"]})
    created = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка", "comment": "важное"}},
    )

    prepared = await stack.call("remove_field", {"slug": "deals", "key": "comment"})
    assert prepared["preview"]["classification"] == "destructive"
    warning = next(
        item for item in prepared["preview"]["warnings"] if item["code"] == "FIELD_DATA_LOSS"
    )
    assert warning["records_with_values"] == 1
    await stack.call("apply_draft", {"draft_id": prepared["draft"]["id"], "confirm_destructive": True})

    removed = await stack.call("get_record", {"slug": "deals", "record_id": created["id"]})
    assert "comment" not in removed["data"]
    audit = await stack.call("get_audit_log", {"operation": "field.remove"})
    assert audit["items"][0]["details"]["records_affected"] == 1

    rollback = await stack.call("rollback_collection", {"slug": "deals", "version": 1})
    preview = rollback["preview"]
    assert any(item["code"] == "ROLLBACK_DATA_RESTORE" for item in preview["warnings"])
    await stack.call("apply_draft", {"draft_id": rollback["draft"]["id"]})

    restored = await stack.call("get_record", {"slug": "deals", "record_id": created["id"]})
    assert restored["data"]["comment"] == "важное"
    rollback_audit = await stack.call("get_audit_log", {"operation": "collection.rollback_data"})
    assert rollback_audit["items"][0]["details"]["restored_records"] == 1


async def test_core_error_is_passed_through(stack):
    is_error, text = await stack.call_raw("get_record", {"slug": "missing", "record_id": 1})
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "NOT_FOUND"
    assert payload["error"]["details"]["collection"] == "missing"


async def test_core_validation_error_is_passed_through(stack):
    await _create_deals(stack)
    is_error, text = await stack.call_raw(
        "list_records",
        {"slug": "deals", "filters": ["unknown:eq:1"]},
    )
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "VALIDATION_ERROR"
    assert payload["error"]["details"]["field"] == "unknown"


async def test_unknown_tool_is_not_found(stack):
    is_error, text = await stack.call_raw("no_such_tool", {})
    assert is_error
    assert text


async def test_core_unavailable():
    server = build_server(make_mcp_settings(), transport=exploding_transport())
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            result = await session.call_tool("list_collections", {})
    finally:
        await server.aclose()
    assert result.isError
    payload = error_payload(result.content[0].text)
    assert payload["error"]["code"] == "CORE_UNAVAILABLE"
    assert payload["error"]["details"]["core_url"]


async def test_health_reports_unreachable_core():
    server = build_server(make_mcp_settings(), transport=exploding_transport())
    try:
        async with open_http_client(server) as client:
            response = await client.get("/health")
    finally:
        await server.aclose()
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["core"]["reachable"] is False
    assert body["core"]["error"] == "CORE_UNAVAILABLE"


async def test_incompatible_core_version_blocks_tools(stack, monkeypatch):
    monkeypatch.setattr(core_meta, "CORE_VERSION", "0.2.0")

    is_error, text = await stack.call_raw("list_collections", {})
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "VERSION_MISMATCH"
    assert payload["error"]["details"] == {
        "core_version": "0.2.0",
        "supported_core": ">=0.1.0,<0.2.0",
    }

    async with open_http_client(stack.server) as client:
        response = await client.get("/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["core"]["reachable"] is True
    assert body["core"]["compatible"] is False
    assert body["core"]["error"] == "VERSION_MISMATCH"
