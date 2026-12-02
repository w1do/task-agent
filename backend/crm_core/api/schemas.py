"""Request payloads of the public HTTP API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class DraftPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[dict[str, Any]] | None = None
    raw: str | None = None
    base_version: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)
    note: str | None = None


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


class PermissionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: str = Field(min_length=1, max_length=80)
    can_read: bool = True
    can_write: bool = False


class SettingsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_mode: bool | None = None


class RollbackPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
