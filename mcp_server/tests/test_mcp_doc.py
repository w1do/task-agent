from __future__ import annotations

import re
from pathlib import Path

import pytest
from helpers import ROOT

from crm_mcp.app import build_server
from crm_mcp.cli import main
from crm_mcp.config import Settings
from crm_mcp.mcp_doc import render_mcp_markdown
from crm_mcp.registry import TOOL_SPECS

HEADING = re.compile(r"^## `([a-z0-9_]+)`$", re.MULTILINE)


async def _tools():
    server = build_server(Settings(mcp_api_key=None, mode="http"))
    try:
        return await server.mcp.list_tools()
    finally:
        await server.aclose()


@pytest.mark.anyio
async def test_mcp_md_matches_registry_and_server(stack) -> None:
    tools = await _tools()
    registered = {tool.name for tool in tools}
    specs = {spec.name for spec in TOOL_SPECS}
    assert registered == specs
    rendered = render_mcp_markdown(tools)
    target = ROOT / "MCP.md"
    assert target.is_file(), "MCP.md отсутствует: выполните crm-mcp docs generate"
    assert target.read_text(encoding="utf-8") == rendered
    headings = set(HEADING.findall(rendered))
    assert headings == specs
    for spec in TOOL_SPECS:
        block_start = rendered.index(f"## `{spec.name}`")
        block = rendered[block_start:]
        if spec.scope:
            assert f"Scope: `{spec.scope}`" in block
        assert f"Модуль: `{spec.module}`" in block
    await stack.call("capabilities")


def test_docs_generate_command_matches_file(tmp_path: Path, capsys) -> None:
    target = tmp_path / "MCP.md"
    assert main(["docs", "generate", "--out", str(target)]) == 0
    assert "MCP.md сгенерирован" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8") == (ROOT / "MCP.md").read_text(encoding="utf-8")


@pytest.mark.anyio
async def test_render_fails_when_registry_and_server_diverge() -> None:
    tools = await _tools()
    with pytest.raises(ValueError):
        render_mcp_markdown(tools[:-1])
