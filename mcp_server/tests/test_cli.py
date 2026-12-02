"""CLI: machine-readable tool list and startup validation."""

from __future__ import annotations

import json

from crm_mcp.cli import main
from crm_mcp.version import SERVER_VERSION, SUPPORTED_CORE


def test_list_tools_json(capsys):
    assert main(["list-tools", "--json"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["name"] == "crm-mcp"
    assert manifest["version"] == SERVER_VERSION
    assert manifest["supported_core"] == SUPPORTED_CORE
    names = {tool["name"] for tool in manifest["tools"]}
    assert {"create_draft", "preview_draft", "apply_draft", "describe_project"} <= names
    for tool in manifest["tools"]:
        assert tool["description"], tool["name"]
        assert tool["input_schema"]["type"] == "object"


def test_list_tools_text(capsys):
    assert main(["list-tools"]) == 0
    output = capsys.readouterr().out
    assert "crm-mcp" in output
    assert "create_collection" in output
