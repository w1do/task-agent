from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=1, max_length=512)


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, max_length=512)


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=1, max_length=256)


class DraftPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[dict[str, Any]] | None = None
    raw: str | None = None
    base_version: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)
    note: str | None = None
    auto: bool | None = None


class DraftPatchPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[dict[str, Any]] | None = None
    raw: str | None = None
    note: str | None = None


class DraftApplyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_destructive: bool = False


class DraftRejectPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class SchemaGeneratePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=200)


class UserCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    display_name: str | None = Field(default=None, max_length=200)
    is_superadmin: bool = False
    locale: str | None = Field(default=None, max_length=10)


class PermissionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: str = Field(min_length=1, max_length=80)
    can_read: bool = True
    can_write: bool = False
    field_read_allow: list[str] | None = None
    field_read_deny: list[str] = Field(default_factory=list)
    field_write_allow: list[str] | None = None
    field_write_deny: list[str] = Field(default_factory=list)
    row_rules: list[dict[str, Any]] = Field(default_factory=list)


class RolePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    permissions: list[dict[str, Any]] = Field(default_factory=list)


class UserRolesPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_ids: list[int] = Field(default_factory=list)


class ApiKeyCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    scopes: list[str] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ModuleConfirmPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class SettingsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_mode: bool | None = None
    locale: str | None = Field(default=None, max_length=10)


class UserLocalePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locale: str | None = Field(default=None, max_length=10)


class RollbackPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class BackupRestorePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class TenantCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)


class ViewCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    kind: Literal["table", "kanban", "calendar", "cards"] = "table"
    config: dict[str, Any] = Field(default_factory=dict)
    shared: bool = False
    is_default: bool = False


class ViewUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Literal["table", "kanban", "calendar", "cards"] | None = None
    config: dict[str, Any] | None = None
    shared: bool | None = None
    is_default: bool | None = None


class ViewDefaultPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view_id: int = Field(ge=1)
