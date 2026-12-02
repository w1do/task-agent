"""Настройки сборки skill-пакета: каталог CRM_SKILL_DIST_DIR и флаг CRM_SKILL_AUTOBUILD."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from helpers import AGENT_KEY, open_stack

from crm_mcp import cli
from crm_mcp.config import Settings
from crm_mcp.skill.build import build_package, package_dir

pytestmark = pytest.mark.anyio

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_DIST = REPO_ROOT / "dist"


def repo_dist_snapshot() -> dict[str, str]:
    """Хэши файлов артефакта <repo>/dist, чтобы доказать его неизменность."""
    if not REPO_DIST.is_dir():
        return {}
    return {
        path.relative_to(REPO_ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(REPO_DIST.rglob("*"))
        if path.is_file()
    }


def test_env_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("CRM_SKILL_DIST_DIR", str(tmp_path / "dist"))
    monkeypatch.setenv("CRM_SKILL_AUTOBUILD", "0")
    settings = Settings()
    assert settings.resolved_skill_dist_dir == tmp_path / "dist"
    assert settings.skill_autobuild is False

    monkeypatch.setenv("CRM_SKILL_DIST_DIR", "")
    monkeypatch.setenv("CRM_SKILL_AUTOBUILD", "")
    defaults = Settings()
    assert defaults.resolved_skill_dist_dir == REPO_ROOT / "dist" / "skill"
    assert defaults.skill_autobuild is True


def test_relative_dist_dir_resolves_against_repo(monkeypatch):
    monkeypatch.setenv("CRM_SKILL_DIST_DIR", "tmp-dist")
    settings = Settings()
    assert settings.resolved_skill_dist_dir == REPO_ROOT / "tmp-dist"
    assert package_dir(settings) == REPO_ROOT / "tmp-dist" / "crm-agent"


async def test_build_uses_configured_dist_dir(tmp_path):
    target = tmp_path / "custom-dist"
    before = repo_dist_snapshot()
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    async with open_stack(core_dir, skill_dist_dir=target) as stack:
        result = await build_package(stack.server)
    assert result.out_dir == target / "crm-agent"
    assert (target / "crm-agent" / "manifest.json").is_file()
    assert repo_dist_snapshot() == before, "сборка в CRM_SKILL_DIST_DIR не должна трогать <repo>/dist"


def test_autobuild_disabled_skips_rebuild(monkeypatch, caplog):
    calls: list[Any] = []

    async def fake_build(server, out_dir=None):
        calls.append(server.settings.skill_dist_dir)
        raise AssertionError("сборка не должна вызываться при CRM_SKILL_AUTOBUILD=0")

    monkeypatch.setattr(cli, "build_package", fake_build)
    settings = Settings(mcp_api_key=AGENT_KEY, skill_autobuild=False)
    with caplog.at_level(logging.INFO):
        cli._rebuild_skill_package(settings)
    assert calls == []
    assert "Автосборка skill-пакета отключена" in caplog.text


def test_autobuild_uses_configured_dist_dir(monkeypatch, tmp_path):
    captured: dict[str, Path] = {}

    async def fake_build(server, out_dir=None):
        captured["dist_dir"] = server.settings.resolved_skill_dist_dir
        return SimpleNamespace(out_dir=tmp_path / "x", content_hash="0" * 12)

    monkeypatch.setattr(cli, "build_package", fake_build)
    settings = Settings(mcp_api_key=AGENT_KEY, skill_dist_dir=tmp_path / "dist")
    cli._rebuild_skill_package(settings)
    assert captured["dist_dir"] == tmp_path / "dist"
