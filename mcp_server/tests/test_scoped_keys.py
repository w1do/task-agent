from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from helpers import (
    error_code,
    error_payload,
    make_mcp_settings,
)
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


async def _core_login(client: httpx.AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "superadmin-pass"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def test_mcp_whoami_scopes_and_forbidden_scope(auto_stack):
    await auto_stack.call("create_collection", {"slug": "deals", "name": "Сделки"})
    await auto_stack.call("create_collection", {"slug": "clients", "name": "Клиенты"})
    core_transport = httpx.ASGITransport(app=auto_stack.core_app)
    async with httpx.AsyncClient(transport=core_transport, base_url="http://core") as core:
        admin = await _core_login(core)
        created = await core.post(
            "/api/keys",
            json={
                "name": "agent-deals",
                "scopes": ["records:read:deals", "schema:read", "schema:draft"],
            },
            headers=admin,
        )
        assert created.status_code == 201, created.text
        key_payload = created.json()
        scoped_key = key_payload["key"]
        key_id = key_payload["id"]

    settings = make_mcp_settings(api_key=scoped_key)
    scoped_server = build_server(settings, transport=core_transport)
    try:
        async with create_connected_server_and_client_session(scoped_server.mcp) as session:
            await session.initialize()

            whoami_result = await session.call_tool("whoami", {})
            assert not whoami_result.isError
            whoami = json.loads(
                "".join(
                    block.text
                    for block in whoami_result.content
                    if getattr(block, "text", None)
                ),
            )
            assert whoami["actor_type"] == "agent"
            assert whoami["legacy_key"] is False
            assert whoami["key_id"] == key_id
            assert set(whoami["scopes"]) == {"records:read:deals", "schema:read", "schema:draft"}

            listed = await session.call_tool("list_records", {"slug": "deals"})
            assert not listed.isError

            modules = await session.call_tool("list_modules", {})
            assert not modules.isError

            forbidden_other = await session.call_tool("list_records", {"slug": "clients"})
            assert forbidden_other.isError
            text = "".join(
                block.text
                for block in forbidden_other.content
                if getattr(block, "text", None)
            )
            assert error_code(text) == "forbidden_scope"
            assert error_payload(text)["error"]["details"]["required_scope"] == "records:read:clients"

            forbidden_write = await session.call_tool(
                "create_record",
                {"slug": "deals", "data": {"title": "Нельзя"}},
            )
            assert forbidden_write.isError
            write_text = "".join(
                block.text
                for block in forbidden_write.content
                if getattr(block, "text", None)
            )
            assert error_code(write_text) == "forbidden_scope"
            assert error_payload(write_text)["error"]["details"]["required_scope"] == "records:write:deals"

            draft = await session.call_tool(
                "create_draft",
                {"operations": [{"op": "create_collection", "slug": "x", "name": "X"}]},
            )
            assert not draft.isError
            draft_payload: dict[str, Any] = json.loads(
                "".join(
                    block.text
                    for block in draft.content
                    if getattr(block, "text", None)
                ),
            )
            draft_id = draft_payload["draft"]["id"]
            forbidden_apply = await session.call_tool(
                "apply_draft",
                {"draft_id": draft_id, "confirm_destructive": True},
            )
            assert forbidden_apply.isError
            apply_text = "".join(
                block.text
                for block in forbidden_apply.content
                if getattr(block, "text", None)
            )
            assert error_code(apply_text) == "forbidden_scope"
            assert error_payload(apply_text)["error"]["details"]["required_scope"] == "schema:apply"
    finally:
        await scoped_server.aclose()


async def test_mcp_revoked_key_is_rejected(auto_stack):
    core_transport = httpx.ASGITransport(app=auto_stack.core_app)
    async with httpx.AsyncClient(transport=core_transport, base_url="http://core") as core:
        admin = await _core_login(core)
        created = (
            await core.post(
                "/api/keys",
                json={"name": "short-lived", "scopes": ["records:read:*"]},
                headers=admin,
            )
        ).json()
        revoked = await core.delete(f"/api/keys/{created['id']}", headers=admin)
        assert revoked.status_code == 200

    settings = make_mcp_settings(api_key=created["key"])
    server = build_server(settings, transport=core_transport)
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            result = await session.call_tool("whoami", {})
            assert result.isError
            text = "".join(
                block.text for block in result.content if getattr(block, "text", None)
            )
            assert error_code(text) == "UNAUTHORIZED"
    finally:
        await server.aclose()
