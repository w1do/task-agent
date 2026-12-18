from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from autoservice_scenario import ScenarioError, run_autoservice_scenario
from helpers import SUPERADMIN_EMAIL, SUPERADMIN_PASSWORD, Stack, make_mcp_settings, open_stack
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


class SessionClient:
    def __init__(self, session: Any) -> None:
        self._session = session

    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self._session.call_tool(tool, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        if result.isError:
            raise ScenarioError(f"{tool} вернул ошибку: {text}")
        return json.loads(text) if text else {}

    async def call_error(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self._session.call_tool(tool, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        if not result.isError:
            raise ScenarioError(f"{tool} должен был вернуть ошибку, а вернул: {text}")
        start = text.find("{")
        if start == -1:
            raise ScenarioError(f"{tool}: в ошибке нет JSON: {text}")
        return json.loads(text[start:])


async def create_scoped_key(core_app: Any, name: str, scopes: list[str]) -> str:
    transport = httpx.ASGITransport(app=core_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://core") as core:
        login = await core.post(
            "/api/auth/login",
            json={"email": SUPERADMIN_EMAIL, "password": SUPERADMIN_PASSWORD},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        created = await core.post(
            "/api/keys",
            json={"name": name, "scopes": scopes},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        return str(created.json()["key"])


@contextlib.asynccontextmanager
async def open_scoped_client(stack: Stack, mode: str, key: str) -> AsyncIterator[SessionClient]:
    settings = make_mcp_settings(api_key=key, mode=mode, skill_autobuild=False)
    server = build_server(
        settings,
        transport=httpx.ASGITransport(app=stack.core_app) if mode == "http" else None,
        core_ctx=stack.core_app.state.ctx if mode == "embedded" else None,
    )
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            yield SessionClient(session)
    finally:
        await server.aclose()


@pytest.mark.parametrize("mode", ["http", "embedded"])
async def test_autoservice_scenario(tmp_path, mode: str) -> None:
    async with open_stack(
        tmp_path,
        mode=mode,
        core_extra={"task_queue_worker_enabled": False},
    ) as stack:
        summary = await run_autoservice_scenario(
            SessionClient(stack.session),
            create_scoped_key=lambda name, scopes: create_scoped_key(stack.core_app, name, scopes),
            open_scoped_client=lambda key: open_scoped_client(stack, mode, key),
        )
    assert summary["funnel_total"] == {"count": 3, "amount_minor": 6000000}
    assert len(summary["deal_ids"]) == 3
    assert len(summary["part_ids"]) == 5
