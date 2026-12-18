from __future__ import annotations

import httpx
import pytest
from helpers import error_code, error_payload, make_mcp_settings
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


async def _admin_headers(client: httpx.AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "superadmin-pass"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def test_tools_list_and_calls_follow_key_scopes(auto_stack) -> None:
    await auto_stack.call("create_collection", {"slug": "deals", "name": "Сделки"})
    await auto_stack.call("create_collection", {"slug": "clients", "name": "Клиенты"})
    await auto_stack.call(
        "create_collection",
        {
            "slug": "notes",
            "name": "Заметки",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    )
    record = await auto_stack.call(
        "create_record",
        {"slug": "notes", "data": {"title": "Заметка"}},
    )
    transport = httpx.ASGITransport(app=auto_stack.core_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://core") as core:
        admin = await _admin_headers(core)
        created = await core.post(
            "/api/keys",
            json={
                "name": "reader",
                "scopes": ["records:read:deals", "schema:read", "schema:draft"],
            },
            headers=admin,
        )
        assert created.status_code == 201, created.text
        scoped_key = created.json()["key"]
    server = build_server(make_mcp_settings(api_key=scoped_key), transport=transport)
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {tool.name for tool in listed.tools}
            assert "list_records" in names
            assert "list_collections" in names
            assert "list_modules" in names
            assert "capabilities" in names
            assert "create_collection" in names
            assert "apply_draft" not in names
            assert "create_record" not in names
            assert "delete_record" not in names
            assert "backup_create" not in names
            assert "list_users" not in names
            assert "get_audit_log" not in names

            ok = await session.call_tool("list_records", {"slug": "deals"})
            assert not ok.isError

            draft = await session.call_tool(
                "create_draft",
                {"operations": [{"op": "create_collection", "slug": "x", "name": "X"}]},
            )
            assert not draft.isError
            import json

            draft_payload = json.loads(
                "".join(
                    block.text for block in draft.content if getattr(block, "text", None)
                ),
            )
            forbidden_apply = await session.call_tool(
                "apply_draft",
                {"draft_id": draft_payload["draft"]["id"], "confirm_destructive": True},
            )
            assert forbidden_apply.isError
            apply_text = "".join(
                block.text
                for block in forbidden_apply.content
                if getattr(block, "text", None)
            )
            assert error_code(apply_text) == "forbidden_scope"
            assert error_payload(apply_text)["error"]["details"]["required_scope"] == "schema:apply"

            forbidden_create = await session.call_tool(
                "create_record",
                {"slug": "deals", "data": {"title": "Нельзя"}},
            )
            assert forbidden_create.isError
            create_text = "".join(
                block.text
                for block in forbidden_create.content
                if getattr(block, "text", None)
            )
            assert error_code(create_text) == "forbidden_scope"
            assert (
                error_payload(create_text)["error"]["details"]["required_scope"]
                == "records:write:deals"
            )

            forbidden_read = await session.call_tool("list_records", {"slug": "clients"})
            assert forbidden_read.isError
            read_text = "".join(
                block.text
                for block in forbidden_read.content
                if getattr(block, "text", None)
            )
            assert error_code(read_text) == "forbidden_scope"
            assert (
                error_payload(read_text)["error"]["details"]["required_scope"]
                == "records:read:clients"
            )

            forbidden_delete = await session.call_tool(
                "delete_record",
                {"slug": "notes", "record_id": record["id"], "confirm": True},
            )
            assert forbidden_delete.isError
            delete_text = "".join(
                block.text
                for block in forbidden_delete.content
                if getattr(block, "text", None)
            )
            assert error_code(delete_text) == "forbidden_scope"
            assert (
                error_payload(delete_text)["error"]["details"]["required_scope"]
                == "records:delete:notes"
            )

            forbidden_users = await session.call_tool("list_users", {})
            assert forbidden_users.isError
            users_text = "".join(
                block.text
                for block in forbidden_users.content
                if getattr(block, "text", None)
            )
            assert error_code(users_text) == "forbidden_scope"
            assert error_payload(users_text)["error"]["details"]["required_scope"] == "admin:*"
    finally:
        await server.aclose()

    remaining = await auto_stack.call("list_records", {"slug": "notes"})
    assert remaining["total"] == 1
    assert remaining["items"][0]["id"] == record["id"]
