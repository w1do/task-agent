"""Project navigation tools: describe_project, search_docs and get_catalog."""

from __future__ import annotations

import json

import pytest
from helpers import exploding_transport, make_mcp_settings, open_stack
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import build_server

pytestmark = pytest.mark.anyio


async def test_describe_project_reports_core_collections_and_modules(stack):
    description = await stack.call("describe_project")
    assert description["core"]["version"] == "0.1.0"
    assert description["core"]["supported_core"] == ">=0.1.0,<0.2.0"
    assert "text" in description["modules"]["active"]
    assert description["collections"] == []
    assert description["rules"]
    assert description["hints"]["safe_changes"] == "crm://safe-changes"


async def test_search_docs_finds_repository_docs(stack):
    result = await stack.call("search_docs", {"query": "коллекц", "limit": 50})
    assert result["matches"], "документация репозитория должна находиться"
    assert any(source.startswith("crm://catalog") for source in result["documents"])
    assert result["catalog_error"] is None


async def test_search_docs_without_docs_returns_empty_matches(tmp_path, monkeypatch):
    monkeypatch.setattr("crm_mcp.tools.project.DOCS_DIR", tmp_path / "missing-docs")
    monkeypatch.setattr("crm_mcp.tools.project.AGENTS_FILE", tmp_path / "missing-agents.md")
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    async with open_stack(core_dir) as stack:
        result = await stack.call("search_docs", {"query": "zzz-nothing-matches"})
    assert result["matches"] == []
    assert result["documents"] == ["crm://catalog (каталог коллекций и модулей из ядра)"]


async def test_search_docs_survives_unreachable_core():
    server = build_server(make_mcp_settings(), transport=exploding_transport())
    try:
        async with create_connected_server_and_client_session(server.mcp) as session:
            await session.initialize()
            result = await session.call_tool("search_docs", {"query": "коллекц"})
    finally:
        await server.aclose()
    assert not result.isError
    payload = json.loads(result.content[0].text)
    assert payload["catalog_error"] == "CORE_UNAVAILABLE"
    assert payload["matches"], "локальная документация читается без ядра"
