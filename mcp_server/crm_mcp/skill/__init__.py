"""Skill package for CRM agents: build, install and compatibility checks."""

from .compat import (
    CompatibilityReport,
    CoreUnavailable,
    SkillError,
    SkillPackageInvalid,
    SkillVersionMismatch,
    evaluate,
    same_major_or_minor,
)

__all__ = [
    "CompatibilityReport",
    "CoreUnavailable",
    "SkillError",
    "SkillPackageInvalid",
    "SkillVersionMismatch",
    "evaluate",
    "same_major_or_minor",
]
