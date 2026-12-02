"""Skill package build: files, metadata, deterministic hash and rebuilds."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import AGENT_KEY, copy_field_modules, open_stack, write_field_module

from crm_mcp.skill.build import (
    CLAUDE_CONFIG_FILE,
    CODEX_CONFIG_FILE,
    MANIFEST_FILE,
    MODULES_FILE,
    SKILL_FILE,
    TOOLS_FILE,
    build_package,
)
from crm_mcp.version import SERVER_VERSION, SUPPORTED_CORE

pytestmark = pytest.mark.anyio

PACKAGE_FILES = (
    MANIFEST_FILE,
    SKILL_FILE,
    TOOLS_FILE,
    MODULES_FILE,
    CLAUDE_CONFIG_FILE,
    CODEX_CONFIG_FILE,
)


def read_manifest(out_dir: Path) -> dict:
    return json.loads((out_dir / MANIFEST_FILE).read_text(encoding="utf-8"))


async def test_build_creates_package_files(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")

    for relative in PACKAGE_FILES:
        assert (result.out_dir / relative).is_file(), relative

    manifest = read_manifest(result.out_dir)
    assert set(manifest) == {
        "skill_name",
        "skill_version",
        "core_version",
        "supported_core",
        "mcp",
        "tools",
        "field_modules",
        "built_at",
        "content_hash",
    }
    assert manifest["skill_name"] == "crm-agent"
    assert manifest["skill_version"] == SERVER_VERSION
    assert manifest["core_version"] == "0.1.0"
    assert manifest["supported_core"] == SUPPORTED_CORE
    assert manifest["mcp"]["url"] == "http://127.0.0.1:8765/mcp"
    assert manifest["mcp"]["api_key_header"] == "X-CRM-Agent-Key"
    assert manifest["mcp"]["api_key_env"] == "CRM_MCP_API_KEY"
    assert manifest["tools"]
    assert manifest["field_modules"]
    assert result.content_hash == manifest["content_hash"]


async def test_tools_match_mcp_server(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")
    manifest = read_manifest(result.out_dir)
    listed = await stack.server.mcp.list_tools()
    assert [
        (tool["name"], tool["description"], tool["input_schema"]) for tool in manifest["tools"]
    ] == [(tool.name, tool.description, tool.inputSchema) for tool in listed]


async def test_field_modules_come_from_core(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")
    manifest = read_manifest(result.out_dir)
    modules = {item["name"]: item for item in manifest["field_modules"]}
    assert {"text", "number", "phone"} <= set(modules)
    assert modules["text"]["status"] == "active"
    assert modules["text"]["version"]
    assert modules["text"]["input_component"]


async def test_skill_md_documents_workflow_and_tools(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")
    skill = (result.out_dir / SKILL_FILE).read_text(encoding="utf-8")
    assert skill.startswith("---\n")
    assert "name: crm-agent" in skill
    assert "description:" in skill
    assert "check_skill_compatibility(skill_version, core_version)" in skill
    assert "confirm_destructive" in skill
    assert "CONFIRMATION_REQUIRED" in skill
    assert "VERSION_MISMATCH" in skill
    assert "create_draft" in skill

    tools_md = (result.out_dir / TOOLS_FILE).read_text(encoding="utf-8")
    assert "## `create_collection`" in tools_md
    assert "## `check_skill_compatibility`" in tools_md

    modules_md = (result.out_dir / MODULES_FILE).read_text(encoding="utf-8")
    assert "| Модуль | Версия | Статус | Компонент ввода |" in modules_md
    assert "text" in modules_md


async def test_mcp_config_snippets_use_env_placeholder(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")
    claude = json.loads((result.out_dir / CLAUDE_CONFIG_FILE).read_text(encoding="utf-8"))
    server = claude["mcpServers"]["crm-mcp"]
    assert server["url"] == "http://127.0.0.1:8765/mcp"
    assert server["headers"]["X-CRM-Agent-Key"] == "${CRM_MCP_API_KEY}"

    codex = (result.out_dir / CODEX_CONFIG_FILE).read_text(encoding="utf-8")
    assert '[mcp_servers.crm-mcp]' in codex
    assert 'bearer_token_env_var = "CRM_MCP_API_KEY"' in codex


async def test_build_is_deterministic(stack, tmp_path):
    first = await build_package(stack.server, out_dir=tmp_path / "a")
    second = await build_package(stack.server, out_dir=tmp_path / "b")
    assert first.content_hash == second.content_hash
    for relative in PACKAGE_FILES:
        if relative == MANIFEST_FILE:
            continue
        assert (tmp_path / "a" / relative).read_bytes() == (tmp_path / "b" / relative).read_bytes(), relative


async def test_rebuild_changes_hash_after_new_field_module(tmp_path):
    modules = copy_field_modules(tmp_path / "field_modules")
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    async with open_stack(core_dir, modules_dir=modules) as stack:
        first = await build_package(stack.server, out_dir=tmp_path / "skill-before")
        write_field_module(modules, "rating")
        await stack.call("rescan_modules")
        rebuilt = await build_package(stack.server, out_dir=tmp_path / "skill-after")

    assert rebuilt.content_hash != first.content_hash
    names = {item["name"] for item in rebuilt.manifest["field_modules"]}
    assert "rating" in names
    rating = next(item for item in rebuilt.manifest["field_modules"] if item["name"] == "rating")
    assert rating["status"] == "active"
    assert "rating" in (rebuilt.out_dir / MODULES_FILE).read_text(encoding="utf-8")


async def test_package_contains_no_api_key(stack, tmp_path):
    result = await build_package(stack.server, out_dir=tmp_path / "skill")
    for relative in PACKAGE_FILES:
        text = (result.out_dir / relative).read_text(encoding="utf-8")
        assert AGENT_KEY not in text, relative
