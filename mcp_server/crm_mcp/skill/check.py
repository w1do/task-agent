"""Check a built or installed skill package against the live server and core."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import DEFAULT_CORE_URL, Settings
from .build import package_dir, read_manifest
from .compat import (
    EXIT_OK,
    CompatibilityReport,
    CoreUnavailable,
    SkillVersionMismatch,
    evaluate,
)
from .environment import Environment, probe_environment


@dataclass(frozen=True)
class CheckResult:
    path: Path
    manifest: dict[str, Any]
    report: CompatibilityReport
    environment: Environment

    @property
    def exit_code(self) -> int:
        return EXIT_OK

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "skill_name": self.manifest.get("skill_name"),
            "package_core": self.manifest.get("core_version"),
            **self.report.to_dict(),
            "environment": self.environment.to_dict(),
        }


async def check_package(settings: Settings, path: str | Path | None = None) -> CheckResult:
    """Read ``manifest.json`` and compare it with the running MCP server and its core."""
    package_path = Path(path).expanduser() if path is not None else package_dir(settings)
    manifest = read_manifest(package_path)
    environment = await probe_environment(settings)
    if not environment.core_reachable or not environment.core_version:
        raise CoreUnavailable(
            f"Ядро ЦРМ недоступно по адресу {settings.core_url or DEFAULT_CORE_URL}",
            details={
                "core_url": environment.core_url,
                "source": environment.source,
                "reason": environment.core_error,
            },
        )
    report = evaluate(
        manifest["skill_version"],
        manifest["core_version"],
        live_core_version=environment.core_version,
        server_version=environment.server_version,
        supported_core=environment.supported_core,
    )
    if not report.compatible:
        raise SkillVersionMismatch(report.message(), details=report.details)
    return CheckResult(path=package_path, manifest=manifest, report=report, environment=environment)
