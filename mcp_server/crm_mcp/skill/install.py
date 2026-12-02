"""Install or update the skill package into an agent skills directory, atomically."""

from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..app import CrmServer
from ..version import SERVER_VERSION
from .build import (
    MANIFEST_FILE,
    SKILL_DIRNAME,
    build_manifest,
    complete_manifest,
    render_files,
    write_package,
)
from .compat import SkillPackageInvalid, SkillVersionMismatch, evaluate

AGENTS: tuple[str, ...] = ("claude-code", "codex", "dir")
SCOPES: tuple[str, ...] = ("user", "project")


@dataclass(frozen=True)
class InstallResult:
    agent: str
    scope: str
    path: Path
    skill_version: str
    previous_version: str | None
    content_hash: str

    @property
    def updated(self) -> bool:
        return self.previous_version is not None

    @property
    def version_change(self) -> str:
        previous = self.previous_version or "не установлен"
        return f"{previous} → {self.skill_version}"


def resolve_target(agent: str, scope: str, dest: str | None) -> Path:
    """Map ``--agent``/``--scope`` to the installation directory."""
    if agent not in AGENTS:
        raise SkillPackageInvalid(
            f"Неизвестный агент: {agent}",
            details={"agent": agent, "available": list(AGENTS)},
        )
    if scope not in SCOPES:
        raise SkillPackageInvalid(
            f"Неизвестный scope: {scope}",
            details={"scope": scope, "available": list(SCOPES)},
        )
    if agent == "dir":
        if not dest:
            raise SkillPackageInvalid(
                "Для --agent dir укажите --dest",
                details={"agent": agent, "scope": scope},
            )
        return Path(dest).expanduser()
    if agent == "claude-code":
        base = Path.home() if scope == "user" else Path.cwd()
        return base / ".claude" / "skills" / SKILL_DIRNAME
    if scope == "project":
        raise SkillPackageInvalid(
            "Для --agent codex поддерживается только --scope user (~/.codex/skills)",
            details={"agent": agent, "scope": scope},
        )
    return Path.home() / ".codex" / "skills" / SKILL_DIRNAME


def installed_version(target: Path) -> str | None:
    """Version of the package already present in ``target`` (``None`` when absent)."""
    manifest_path = target / MANIFEST_FILE
    if not manifest_path.is_file():
        return None
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = payload.get("skill_version") if isinstance(payload, dict) else None
    return version if isinstance(version, str) and version else None


def _atomic_replace(target: Path, manifest: dict[str, Any], files: dict[str, str]) -> None:
    """Write the package into a sibling temp dir, then swap it in with renames."""
    target.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    staging = target.parent / f".{target.name}.new-{token}"
    backup = target.parent / f".{target.name}.old-{token}"
    try:
        write_package(staging, manifest, files)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    moved_old = False
    try:
        if target.exists():
            target.rename(backup)
            moved_old = True
        staging.rename(target)
    except OSError:
        if moved_old and backup.exists() and not target.exists():
            backup.rename(target)
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if moved_old:
        shutil.rmtree(backup, ignore_errors=True)


async def install_package(
    server: CrmServer,
    *,
    agent: str,
    scope: str = "user",
    dest: str | None = None,
) -> InstallResult:
    """Build, validate and atomically install the package for the chosen agent."""
    target = resolve_target(agent, scope, dest)
    manifest = await build_manifest(server)
    report = evaluate(
        manifest["skill_version"],
        manifest["core_version"],
        live_core_version=manifest["core_version"],
        server_version=SERVER_VERSION,
        supported_core=manifest["supported_core"],
    )
    if not report.compatible:
        raise SkillVersionMismatch(report.message(), details=report.details)

    files = render_files(manifest)
    complete = complete_manifest(manifest, files)
    previous = installed_version(target)
    _atomic_replace(target, complete, files)
    return InstallResult(
        agent=agent,
        scope=scope,
        path=target,
        skill_version=complete["skill_version"],
        previous_version=previous,
        content_hash=complete["content_hash"],
    )
