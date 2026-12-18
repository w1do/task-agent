from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from helpers import make_mcp_settings, open_stack
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server
from crm_mcp.registry import ToolSpec

pytestmark = pytest.mark.anyio


async def _admin_headers(client: httpx.AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "superadmin-pass"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _call(session: Any, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    result = await session.call_tool(name, arguments or {})
    assert not result.isError, result
    text = "".join(block.text for block in result.content if getattr(block, "text", None))
    return json.loads(text)


async def test_capabilities_lists_available_tools_and_mode(stack) -> None:
    payload = await stack.call("capabilities")
    assert payload["mode"] == "http"
    assert payload["version"] == "0.1.0"
    assert payload["core_version"] == "0.1.0"
    assert "capabilities" in payload["available"]
    assert "list_records" in payload["available"]
    assert "apply_draft" in payload["available"]
    assert payload["hidden"] == []
    assert set(payload["tools"]["available"]) == set(payload["available"])
    assert payload["key"]["actor_type"] == "agent"
    assert "records:read:*" in payload["scopes"]


async def test_capabilities_hides_tool_by_scope(tmp_path) -> None:
    async with open_stack(tmp_path) as stack:
        transport = httpx.ASGITransport(app=stack.core_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://core") as core:
            admin = await _admin_headers(core)
            created = await core.post(
                "/api/keys",
                json={
                    "name": "reader",
                    "scopes": ["records:read:deals", "schema:read"],
                },
                headers=admin,
            )
            assert created.status_code == 201, created.text
            scoped_key = created.json()["key"]
        server = build_server(
            make_mcp_settings(api_key=scoped_key),
            transport=transport,
        )
        try:
            async with create_connected_server_and_client_session(server.mcp) as session:
                await session.initialize()
                payload = await _call(session, "capabilities")
        finally:
            await server.aclose()
    assert set(payload["scopes"]) == {"records:read:deals", "schema:read"}
    assert "list_records" in payload["available"]
    assert "list_collections" in payload["available"]
    assert "create_record" not in payload["available"]
    hidden = {item["name"]: item for item in payload["hidden"]}
    assert hidden["create_record"]["reason"] == "missing_scope"
    assert hidden["create_record"]["required_scope"] == "records:write:{collection}"
    assert hidden["apply_draft"]["reason"] == "missing_scope"
    assert hidden["apply_draft"]["required_scope"] == "schema:apply"
    assert hidden["backup_create"]["required_scope"] == "admin:*"


async def test_capabilities_reports_disabled_module(tmp_path) -> None:
    async with open_stack(tmp_path, disabled_modules=["backups"]) as stack:
        payload = await stack.call("capabilities")
    hidden = {item["name"]: item for item in payload["hidden"]}
    assert hidden["backup_create"]["reason"] == "module_disabled"
    assert hidden["backup_list"]["reason"] == "module_disabled"
    assert "backup_create" not in payload["available"]
    assert "backups" in payload["modules"]["disabled"]
    assert "backups" not in payload["modules"]["enabled"]


async def test_capabilities_reports_config_error_for_unregistered_spec(
    stack,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import crm_mcp.tools.capabilities as capabilities_tool

    specs = (*capabilities_tool.TOOL_SPECS, ToolSpec("ghost_tool", None, "project"))
    monkeypatch.setattr(capabilities_tool, "TOOL_SPECS", specs)
    payload = await stack.call("capabilities")
    hidden = {item["name"]: item for item in payload["hidden"]}
    assert hidden["ghost_tool"]["reason"] == "config_error"
    assert hidden["ghost_tool"]["detail"] == "not_registered"


async def test_capabilities_reports_embedded_mode(tmp_path) -> None:
    async with open_stack(tmp_path, mode="embedded") as stack:
        payload = await stack.call("capabilities")
    assert payload["mode"] == "embedded"
    assert "list_records" in payload["available"]
