"""Build the skill package from live CRM core and MCP server metadata."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.server.fastmcp.exceptions import ToolError

from ..app import CrmServer
from ..config import Settings
from ..errors import CORE_UNAVAILABLE, error_code, error_message
from ..version import SERVER_VERSION, SUPPORTED_CORE
from . import render
from .compat import CoreUnavailable, SkillError, SkillPackageInvalid
from .environment import mcp_url

SKILL_NAME = "crm-agent"
SKILL_DIRNAME = "crm-agent"

MANIFEST_FILE = "manifest.json"
SKILL_FILE = "SKILL.md"
TOOLS_FILE = "reference/tools.md"
MODULES_FILE = "reference/field-modules.md"
CLAUDE_CONFIG_FILE = "mcp/claude-code/.mcp.json"
CODEX_CONFIG_FILE = "mcp/codex/config.toml"


@dataclass(frozen=True)
class BuildResult:
    out_dir: Path
    manifest: dict[str, Any]
    content_hash: str
    files: tuple[str, ...]

    @property
    def skill_version(self) -> str:
        return str(self.manifest["skill_version"])

    @property
    def core_version(self) -> str:
        return str(self.manifest["core_version"])


def package_dir(settings: Settings) -> Path:
    """Каталог пакета: ``<CRM_SKILL_DIST_DIR>/crm-agent`` (по умолчанию ``<repo>/dist/skill/crm-agent``)."""
    return settings.resolved_skill_dist_dir / SKILL_DIRNAME


def _skill_error_from_tool(exc: ToolError) -> SkillError:
    code = error_code(exc)
    if code == CORE_UNAVAILABLE:
        return CoreUnavailable(
            "Ядро ЦРМ недоступно: skill-пакет собирается из живых метаданных ядра",
            details={"reason": error_message(exc)},
        )
    return SkillError(error_message(exc), details={"code": code})


async def build_manifest(server: CrmServer) -> dict[str, Any]:
    """Collect the manifest payload from the live core, the module registry and the MCP server."""
    client = server.client
    try:
        meta = await client.meta()
        modules = await client.request("GET", "/api/modules")
    except ToolError as exc:
        raise _skill_error_from_tool(exc) from exc
    tools = await server.mcp.list_tools()
    return {
        "skill_name": SKILL_NAME,
        "skill_version": SERVER_VERSION,
        "core_version": meta["core_version"],
        "supported_core": SUPPORTED_CORE,
        "mcp": {
            "server": "crm-mcp",
            "server_version": SERVER_VERSION,
            "transport": "streamable-http",
            "url": mcp_url(server.settings),
            "api_key_header": "X-CRM-Agent-Key",
            "api_key_env": "CRM_MCP_API_KEY",
        },
        "tools": [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": tool.inputSchema,
            }
            for tool in tools
        ],
        "field_modules": [
            {
                "name": module.get("name"),
                "version": module.get("version"),
                "status": module.get("status"),
                "input_component": module.get("input_component"),
            }
            for module in modules.get("modules", [])
        ],
    }


def render_files(manifest: dict[str, Any]) -> dict[str, str]:
    """Render every package file except ``manifest.json`` itself."""
    return {
        SKILL_FILE: render.skill_markdown(manifest),
        TOOLS_FILE: render.tools_markdown(manifest),
        MODULES_FILE: render.field_modules_markdown(manifest),
        CLAUDE_CONFIG_FILE: render.claude_code_config(manifest),
        CODEX_CONFIG_FILE: render.codex_config(manifest),
    }


def content_hash(files: dict[str, str]) -> str:
    """Stable sha256 over the rendered files (path + content), independent of ``built_at``."""
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[path].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def complete_manifest(manifest: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
    return {
        **manifest,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "content_hash": content_hash(files),
    }


def write_package(out_dir: Path, manifest: dict[str, Any], files: dict[str, str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for relative, text in files.items():
        path = out_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    (out_dir / MANIFEST_FILE).write_text(manifest_text, encoding="utf-8")


def read_manifest(path: Path) -> dict[str, Any]:
    """Read and validate ``manifest.json`` of a built or installed package."""
    manifest_path = path / MANIFEST_FILE
    if not manifest_path.is_file():
        raise SkillPackageInvalid(
            f"В каталоге нет manifest.json: {manifest_path}",
            details={"path": str(manifest_path)},
        )
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SkillPackageInvalid(
            f"Не удалось прочитать manifest.json: {exc}",
            details={"path": str(manifest_path)},
        ) from exc
    if not isinstance(payload, dict):
        raise SkillPackageInvalid(
            "manifest.json должен быть JSON-объектом",
            details={"path": str(manifest_path)},
        )
    for key in ("skill_name", "skill_version", "core_version"):
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise SkillPackageInvalid(
                f"В manifest.json отсутствует поле {key}",
                details={"path": str(manifest_path), "field": key},
            )
    return payload


async def build_package(server: CrmServer, out_dir: str | Path | None = None) -> BuildResult:
    """Build (or rebuild) the skill package into ``out_dir`` (defaults to ``dist/skill/crm-agent``)."""
    manifest = await build_manifest(server)
    files = render_files(manifest)
    complete = complete_manifest(manifest, files)
    target = Path(out_dir).expanduser() if out_dir is not None else package_dir(server.settings)
    write_package(target, complete, files)
    return BuildResult(
        out_dir=target,
        manifest=complete,
        content_hash=complete["content_hash"],
        files=tuple(sorted([*files, MANIFEST_FILE])),
    )
