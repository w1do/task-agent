"""Skill package CLI: build output parity with ``list-tools`` and ``check`` exit codes."""

from __future__ import annotations

import json
from pathlib import Path

from helpers import make_mcp_settings, prepare_cli_env, running_core, running_mcp

from crm_mcp.cli import main
from crm_mcp.skill.build import MANIFEST_FILE
from crm_mcp.version import SERVER_VERSION


def read_manifest(out_dir: Path) -> dict:
    return json.loads((out_dir / MANIFEST_FILE).read_text(encoding="utf-8"))


def edit_manifest(out_dir: Path, **changes) -> None:
    manifest = read_manifest(out_dir)
    manifest.update(changes)
    (out_dir / MANIFEST_FILE).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def build_package(monkeypatch, tmp_path, capsys) -> Path:
    out = tmp_path / "skill"
    capsys.readouterr()
    assert main(["skill", "build", "--out", str(out)]) == 0
    return out


def test_build_output_matches_list_tools(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        out = build_package(monkeypatch, tmp_path, capsys)
        build_output = capsys.readouterr().out
        assert main(["list-tools", "--json"]) == 0
        listed = json.loads(capsys.readouterr().out)

    manifest = read_manifest(out)
    assert "Skill-пакет собран" in build_output
    assert manifest["skill_version"] == SERVER_VERSION
    assert manifest["core_version"] == "0.1.0"
    assert [(tool["name"], tool["description"], tool["input_schema"]) for tool in manifest["tools"]] == [
        (tool["name"], tool["description"], tool["input_schema"]) for tool in listed["tools"]
    ]


def test_check_succeeds_for_compatible_package(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        out = build_package(monkeypatch, tmp_path, capsys)
        capsys.readouterr()
        assert main(["skill", "check", "--path", str(out)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["compatible"] is True
    assert payload["skill"] == SERVER_VERSION
    assert payload["core"] == "0.1.0"
    assert payload["package_core"] == "0.1.0"
    assert payload["environment"]["source"] == "core-meta"
    assert payload["environment"]["core_reachable"] is True


def test_check_uses_mcp_health_when_server_is_running(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        out = build_package(monkeypatch, tmp_path, capsys)
        with running_mcp(make_mcp_settings(core_url=core_url)) as base_url:
            monkeypatch.setenv("CRM_MCP_PORT", base_url.rsplit(":", 1)[1])
            capsys.readouterr()
            assert main(["skill", "check", "--path", str(out)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["environment"]["source"] == "mcp-health"
    assert payload["compatible"] is True
    assert payload["core"] == "0.1.0"


def test_check_reports_skill_version_mismatch(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        out = build_package(monkeypatch, tmp_path, capsys)
        edit_manifest(out, skill_version="0.2.0")
        capsys.readouterr()
        assert main(["skill", "check", "--path", str(out)]) == 3

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_VERSION_MISMATCH"
    assert payload["error"]["details"] == {"skill": "0.2.0", "server": "0.1.0", "core": "0.1.0"}


def test_check_reports_core_version_mismatch(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        out = build_package(monkeypatch, tmp_path, capsys)
        edit_manifest(out, core_version="0.3.0")
        capsys.readouterr()
        assert main(["skill", "check", "--path", str(out)]) == 3

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_VERSION_MISMATCH"
    assert set(payload["error"]["details"]) == {"skill", "server", "core"}
    assert payload["error"]["details"]["core"] == "0.1.0"


def test_check_reports_core_unavailable(monkeypatch, tmp_path, capsys):
    prepare_cli_env(monkeypatch, "http://127.0.0.1:1", tmp_path)
    missing = tmp_path / "skill"
    missing.mkdir()
    (missing / MANIFEST_FILE).write_text(
        json.dumps(
            {
                "skill_name": "crm-agent",
                "skill_version": SERVER_VERSION,
                "core_version": "0.1.0",
            },
        ),
        encoding="utf-8",
    )
    assert main(["skill", "check", "--path", str(missing)]) == 4

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "CORE_UNAVAILABLE"
    assert payload["error"]["details"]["core_url"] == "http://127.0.0.1:1"


def test_check_reports_invalid_package(monkeypatch, tmp_path, capsys):
    prepare_cli_env(monkeypatch, "http://127.0.0.1:1", tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["skill", "check", "--path", str(empty)]) == 2

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_PACKAGE_INVALID"


def test_skill_build_requires_api_key(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CRM_MCP_API_KEY", "")
    assert main(["skill", "build", "--out", str(tmp_path / "skill")]) == 2
    assert "CRM_MCP_API_KEY" in capsys.readouterr().err


def test_startup_rebuild_failure_is_logged_not_fatal(monkeypatch, caplog):
    import logging

    from crm_mcp.cli import _rebuild_skill_package
    from crm_mcp.config import Settings
    from crm_mcp.skill.compat import SkillError

    async def boom(_server):
        raise SkillError("сборка недоступна")

    monkeypatch.setattr("crm_mcp.cli.build_package", boom)
    settings = Settings(mcp_api_key="test-key", core_url="http://127.0.0.1:1")
    with caplog.at_level(logging.WARNING):
        _rebuild_skill_package(settings)

    assert "не удалось пересобрать skill-пакет" in caplog.text.lower()
