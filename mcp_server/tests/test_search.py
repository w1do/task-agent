from __future__ import annotations

import json

import httpx
import pytest
from helpers import error_code, error_payload, make_mcp_settings
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


async def _prepare(stack) -> dict[str, list[int]]:
    deals_draft = await stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    )
    await stack.call("apply_draft", {"draft_id": deals_draft["draft"]["id"]})
    clients_draft = await stack.call(
        "create_collection",
        {
            "slug": "clients",
            "name": "Клиенты",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    )
    await stack.call("apply_draft", {"draft_id": clients_draft["draft"]["id"]})
    deals: list[int] = []
    clients: list[int] = []
    for index in range(3):
        record = await stack.call(
            "create_record",
            {"slug": "deals", "data": {"title": f"Кот сделка {index}"}},
        )
        deals.append(int(record["id"]))
    for index in range(2):
        record = await stack.call(
            "create_record",
            {"slug": "clients", "data": {"title": f"Кот клиент {index}"}},
        )
        clients.append(int(record["id"]))
    return {"deals": deals, "clients": clients}


async def test_search_records_across_collections(stack) -> None:
    ids = await _prepare(stack)
    payload = await stack.call("search_records", {"query": "кот"})
    assert payload["total"] == 5
    assert {item["id"] for item in payload["items"]} == {
        *ids["deals"],
        *ids["clients"],
    }
    assert {item["slug"] for item in payload["collections"]} == {"deals", "clients"}
    assert payload["limit"] == 20
    assert payload["next_cursor"] is None

    filtered = await stack.call(
        "search_records",
        {"query": "кот", "collections": ["deals"]},
    )
    assert filtered["total"] == 3
    assert {item["collection"] for item in filtered["items"]} == {"deals"}

    missing = await stack.call("search_records", {"query": "нет такого"})
    assert missing["total"] == 0
    assert missing["items"] == []
    assert missing["next_cursor"] is None

    is_error, text = await stack.call_raw("search_records", {"query": "  "})
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"


async def test_search_records_cursor_and_deleted_filter(stack) -> None:
    ids = await _prepare(stack)
    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": ids["deals"][0], "confirm": True},
    )
    collected: list[int] = []
    cursor = None
    while True:
        arguments = {"query": "кот", "limit": 2}
        if cursor:
            arguments["cursor"] = cursor
        page = await stack.call("search_records", arguments)
        assert page["total"] == 4
        collected.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(collected) == 4
    assert len(set(collected)) == 4
    assert ids["deals"][0] not in collected

    is_error, text = await stack.call_raw(
        "search_records",
        {"query": "кот", "cursor": "broken"},
    )
    assert is_error is True
    assert error_code(text) == "VALIDATION_ERROR"


async def _admin_headers(client: httpx.AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "superadmin-pass"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def test_search_respects_key_scopes(auto_stack) -> None:
    await _prepare(auto_stack)
    transport = httpx.ASGITransport(app=auto_stack.core_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://core") as core:
        admin = await _admin_headers(core)
        created = await core.post(
            "/api/keys",
            json={"name": "deals-reader", "scopes": ["records:read:deals"]},
            headers=admin,
        )
        assert created.status_code == 201, created.text
        scoped_key = created.json()["key"]
        no_records = await core.post(
            "/api/keys",
            json={"name": "schema-only", "scopes": ["schema:read"]},
            headers=admin,
        )
        assert no_records.status_code == 201, no_records.text
        schema_key = no_records.json()["key"]

    server = build_server(make_mcp_settings(api_key=scoped_key), transport=transport)
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            listed = await session.call_tool("search_records", {"query": "кот"})
            assert not listed.isError
            payload = json.loads(
                "".join(
                    block.text for block in listed.content if getattr(block, "text", None)
                ),
            )
            assert payload["total"] == 3
            assert {item["collection"] for item in payload["items"]} == {"deals"}
            forbidden = await session.call_tool(
                "search_records",
                {"query": "кот", "collections": ["clients"]},
            )
            assert forbidden.isError
            text = "".join(
                block.text for block in forbidden.content if getattr(block, "text", None)
            )
            assert error_code(text) == "forbidden_scope"
            assert (
                error_payload(text)["error"]["details"]["required_scope"]
                == "records:read:clients"
            )
    finally:
        await server.aclose()

    server = build_server(make_mcp_settings(api_key=schema_key), transport=transport)
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert "search_records" not in {tool.name for tool in tools.tools}
            denied = await session.call_tool("search_records", {"query": "кот"})
            assert denied.isError
            text = "".join(
                block.text for block in denied.content if getattr(block, "text", None)
            )
            assert error_code(text) == "forbidden_scope"
            assert (
                error_payload(text)["error"]["details"]["required_scope"]
                == "records:read:*"
            )
    finally:
        await server.aclose()
