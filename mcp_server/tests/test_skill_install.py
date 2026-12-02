"""Skill package install: agent targets, atomic updates and compatibility refusals."""

from __future__ import annotations

import json
from pathlib import Path

from helpers import AGENT_KEY, prepare_cli_env, running_core

from crm_mcp.cli import main
from crm_mcp.skill.install import SCOPES, resolve_target


def package_files(target: Path) -> list[str]:
    return sorted(path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file())


def test_install_claude_code_user(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        home = prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "claude-code"]) == 0

    target = home / ".claude" / "skills" / "crm-agent"
    assert (target / "manifest.json").is_file()
    assert (target / "SKILL.md").is_file()
    assert (target / "reference" / "tools.md").is_file()
    assert (target / "mcp" / "codex" / "config.toml").is_file()
    output = capsys.readouterr().out
    assert "установлен" in output
    assert "не установлен → 0.1.0" in output
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["skill_version"] == "0.1.0"


def test_install_codex_user(monkeypatch, tmp_path):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        home = prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "codex"]) == 0

    target = home / ".codex" / "skills" / "crm-agent"
    assert (target / "manifest.json").is_file()
    assert (target / "SKILL.md").is_file()


def test_install_claude_code_project_scope(monkeypatch, tmp_path):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        monkeypatch.chdir(project)
        assert main(["skill", "install", "--agent", "claude-code", "--scope", "project"]) == 0

    target = project / ".claude" / "skills" / "crm-agent"
    assert (target / "manifest.json").is_file()
    assert not (tmp_path / "home" / ".claude").exists()


def test_install_dir_agent_requires_dest(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "dir"]) == 2

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_PACKAGE_INVALID"

    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        dest = tmp_path / "custom" / "crm-agent"
        assert main(["skill", "install", "--agent", "dir", "--dest", str(dest)]) == 0
    assert (dest / "manifest.json").is_file()


def test_install_updates_existing_package(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        home = prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "claude-code"]) == 0
        target = home / ".claude" / "skills" / "crm-agent"
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        manifest["skill_version"] = "0.1.5"
        (target / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        capsys.readouterr()
        assert main(["skill", "install", "--agent", "claude-code"]) == 0

    output = capsys.readouterr().out
    assert "обновлён" in output
    assert "0.1.5 → 0.1.0" in output
    updated = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert updated["skill_version"] == "0.1.0"
    leftovers = [path.name for path in target.parent.iterdir() if path.name.startswith(".crm-agent")]
    assert leftovers == []
    assert package_files(target)


def test_install_refuses_incompatible_package(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        home = prepare_cli_env(monkeypatch, core_url, tmp_path)
        monkeypatch.setattr("crm_mcp.skill.install.SERVER_VERSION", "2.0.0")
        assert main(["skill", "install", "--agent", "claude-code"]) == 3

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_VERSION_MISMATCH"
    assert set(payload["error"]["details"]) == {"skill", "server", "core"}
    assert not (home / ".claude" / "skills" / "crm-agent").exists()


def test_install_codex_project_scope_is_rejected(monkeypatch, tmp_path, capsys):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "codex", "--scope", "project"]) == 2

    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SKILL_PACKAGE_INVALID"


def test_install_requires_api_key(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CRM_MCP_API_KEY", "")
    assert main(["skill", "install", "--agent", "claude-code"]) == 2
    captured = capsys.readouterr()
    assert "CRM_MCP_API_KEY" in captured.err


def test_install_contains_no_api_key(monkeypatch, tmp_path):
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    with running_core(core_dir) as (core_url, _settings):
        home = prepare_cli_env(monkeypatch, core_url, tmp_path)
        assert main(["skill", "install", "--agent", "claude-code"]) == 0

    target = home / ".claude" / "skills" / "crm-agent"
    for relative in package_files(target):
        assert AGENT_KEY not in (target / relative).read_text(encoding="utf-8"), relative


def test_resolve_target_defaults():
    assert SCOPES == ("user", "project")
    from pathlib import Path

    assert resolve_target("dir", "user", "/tmp/some-dir") == Path("/tmp/some-dir")
    assert resolve_target("claude-code", "user", None) == Path.home() / ".claude" / "skills" / "crm-agent"
    assert resolve_target("codex", "user", None) == Path.home() / ".codex" / "skills" / "crm-agent"
