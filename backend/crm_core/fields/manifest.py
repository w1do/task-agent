from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import semver

_NAME_PATTERN = r"^[a-z][a-z0-9_]*$"
_HANDLER_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*$"
class UiSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    widget: Literal[
        "text",
        "textarea",
        "number",
        "money",
        "date",
        "datetime",
        "select",
        "multiselect",
        "checkbox",
        "phone",
        "email",
        "url",
        "status",
        "ref",
        "ref_many",
        "readonly",
        "color",
        "json",
    ]
    props: dict[str, Any] = Field(default_factory=dict)
    list_cell: str | dict[str, Any] | None = None
    filter: str | None = Field(default=None, min_length=1, max_length=64)


class ModuleMigration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    handler: str = Field(pattern=_HANDLER_PATTERN)
    from_module: str | None = Field(default=None, pattern=_NAME_PATTERN)
    from_version: str = "*"
    to_version: str = "*"
    description: str = ""

    @field_validator("from_version", "to_version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        if value != "*" and not semver.is_valid(value):
            raise ValueError(f"Некорректная версия миграции: {value!r}")
        return value


class ModuleManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=_NAME_PATTERN, max_length=64)
    version: str
    core_compat: str
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    input_component: str = Field(min_length=1, max_length=200)
    config_schema: dict[str, Any] = Field(default_factory=dict)
    value_schema: dict[str, Any] = Field(default_factory=dict)
    ui_schema: UiSchema | None = None
    migrations: list[ModuleMigration] = Field(default_factory=list)

    @field_validator("version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        if not semver.is_valid(value):
            raise ValueError(f"Версия модуля должна быть semver: {value!r}")
        return value

    @field_validator("core_compat")
    @classmethod
    def _check_core_compat(cls, value: str) -> str:
        if not semver.is_valid_range(value):
            raise ValueError(f"Некорректный диапазон core_compat: {value!r}")
        return value

    def is_core_compatible(self, core_version: str) -> bool:
        return semver.satisfies(core_version, self.core_compat)
