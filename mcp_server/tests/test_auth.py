"""Incoming client authentication, the public health endpoint and startup validation."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import AGENT_KEY, INITIALIZE_REQUEST, ROOT, open_http_client

from crm_mcp.cli import main
from crm_mcp.config import MissingApiKey, Settings
from crm_mcp.version import SUPPORTED_CORE

pytestmark = pytest.mark.anyio


async def test_health_is_public_and_reports_core(stack):
    async with open_http_client(stack.server) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["server"]["version"]
    assert body["server"]["supported_core"] == SUPPORTED_CORE
    assert body["core"]["reachable"] is True
    assert body["core"]["version"] == "0.1.0"
    assert body["core"]["compatible"] is True
    assert body["core"]["error"] is None


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-CRM-Agent-Key": "wrong-key"},
        {"Authorization": "Bearer wrong-key"},
    ],
)
async def test_mcp_rejects_missing_or_wrong_key(stack, headers):
    async with open_http_client(stack.server) as client:
        response = await client.post("/mcp", json=INITIALIZE_REQUEST, headers=headers)
    assert response.status_code == 401
    payload = response.json()
    assert payload["error"]["code"] == "UNAUTHORIZED"
    assert "wrong-key" not in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {"X-CRM-Agent-Key": AGENT_KEY},
        {"Authorization": f"Bearer {AGENT_KEY}"},
    ],
)
async def test_mcp_accepts_valid_key(stack, headers):
    async with open_http_client(stack.server) as client:
        response = await client.post(
            "/mcp",
            json=INITIALIZE_REQUEST,
            headers={**headers, "Accept": "application/json, text/event-stream"},
        )
    assert response.status_code == 200


def test_settings_without_key_are_rejected():
    settings = Settings(mcp_api_key=None, core_url="http://127.0.0.1:8000")
    assert settings.api_key == ""
    with pytest.raises(MissingApiKey) as excinfo:
        settings.require_api_key()
    assert "CRM_MCP_API_KEY" in str(excinfo.value)
    assert AGENT_KEY not in str(excinfo.value)


def test_serve_returns_nonzero_without_key(monkeypatch, capsys):
    monkeypatch.setenv("CRM_MCP_API_KEY", "")
    assert main(["serve"]) == 2
    captured = capsys.readouterr()
    assert "CRM_MCP_API_KEY" in captured.err
    assert AGENT_KEY not in captured.err + captured.out


def test_serve_process_exits_without_key():
    env = {**os.environ, "CRM_MCP_API_KEY": ""}
    completed = subprocess.run(
        [sys.executable, "-m", "crm_mcp", "serve"],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=str(ROOT / "mcp_server"),
    )
    assert completed.returncode != 0
    assert "CRM_MCP_API_KEY" in completed.stderr
    assert AGENT_KEY not in completed.stdout + completed.stderr


async def test_tools_work_for_valid_key(stack):
    async with open_http_client(stack.server) as client:
        response = await client.post(
            "/mcp",
            json=INITIALIZE_REQUEST,
            headers={"X-CRM-Agent-Key": AGENT_KEY, "Accept": "application/json, text/event-stream"},
        )
    assert response.status_code == 200
    # The in-memory session authorised with the same key still reaches the core.
    listing = await stack.call("list_collections")
    assert listing["items"] == []


def test_mcp_server_dir_exists() -> None:
    assert Path(ROOT / "mcp_server" / "crm_mcp").is_dir()
