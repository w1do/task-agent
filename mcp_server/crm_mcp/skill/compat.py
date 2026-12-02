"""Semver compatibility rules for skill packages against the MCP server and the core."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..errors import CORE_UNAVAILABLE
from ..version import SERVER_VERSION, SUPPORTED_CORE, matches, parse_version

SKILL_VERSION_MISMATCH = "SKILL_VERSION_MISMATCH"
SKILL_PACKAGE_INVALID = "SKILL_PACKAGE_INVALID"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_PACKAGE_INVALID = 2
EXIT_MISMATCH = 3
EXIT_CORE_UNAVAILABLE = 4


def same_major_or_minor(version: str, reference: str) -> bool:
    """Совместимо, если совпадает major, а при major ``0`` — ещё и minor."""
    parsed = parse_version(version)
    other = parse_version(reference)
    if parsed is None or other is None:
        return False
    if parsed[0] != other[0]:
        return False
    if parsed[0] == 0:
        return parsed[1] == other[1]
    return True


class SkillError(Exception):
    """Failure of a skill command carrying a machine-readable code and an exit code."""

    code = "SKILL_ERROR"
    exit_code = EXIT_ERROR

    def __init__(self, message: str, *, details: Any = None) -> None:
        self.message = message
        self.details = details if details is not None else {}
        super().__init__(message)

    def to_payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class SkillPackageInvalid(SkillError):
    code = SKILL_PACKAGE_INVALID
    exit_code = EXIT_PACKAGE_INVALID


class SkillVersionMismatch(SkillError):
    code = SKILL_VERSION_MISMATCH
    exit_code = EXIT_MISMATCH


class CoreUnavailable(SkillError):
    code = CORE_UNAVAILABLE
    exit_code = EXIT_CORE_UNAVAILABLE


@dataclass(frozen=True)
class CompatibilityReport:
    """Result of comparing a skill package with the running server and its core."""

    skill_version: str
    server_version: str
    core_version: str
    supported_core: str
    skill_compatible: bool
    core_compatible: bool

    @property
    def compatible(self) -> bool:
        return self.skill_compatible and self.core_compatible

    @property
    def details(self) -> dict[str, str]:
        return {"skill": self.skill_version, "server": self.server_version, "core": self.core_version}

    def message(self) -> str:
        return (
            f"Skill-пакет {self.skill_version} несовместим с сервером MCP {self.server_version} "
            f"и ядром {self.core_version}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "compatible": self.compatible,
            "skill": self.skill_version,
            "server": self.server_version,
            "core": self.core_version,
            "supported_core": self.supported_core,
            "checks": {
                "skill_vs_server": self.skill_compatible,
                "core_vs_live_core": self.core_compatible,
            },
        }


def evaluate(
    skill_version: str,
    core_version: str,
    *,
    live_core_version: str,
    server_version: str = SERVER_VERSION,
    supported_core: str = SUPPORTED_CORE,
) -> CompatibilityReport:
    """Compare package versions with the live server and core versions."""
    skill_compatible = same_major_or_minor(skill_version, server_version)
    core_compatible = same_major_or_minor(core_version, live_core_version) and matches(
        live_core_version,
        supported_core,
    )
    return CompatibilityReport(
        skill_version=skill_version,
        server_version=server_version,
        core_version=live_core_version,
        supported_core=supported_core,
        skill_compatible=skill_compatible,
        core_compatible=core_compatible,
    )
