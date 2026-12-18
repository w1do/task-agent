from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent
ENV_FILE = REPO_ROOT / ".env"

DEFAULT_CORE_URL = "http://127.0.0.1:8000"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_SKILL_DIST_DIR = REPO_ROOT / "dist" / "skill"


class MissingApiKey(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    mcp_api_key: SecretStr | None = Field(default=None, validation_alias="CRM_MCP_API_KEY")
    core_url: str = Field(default=DEFAULT_CORE_URL, validation_alias="CRM_CORE_URL")
    host: str = Field(default=DEFAULT_HOST, validation_alias="CRM_MCP_HOST")
    port: int = Field(default=DEFAULT_PORT, validation_alias="CRM_MCP_PORT")
    skill_dist_dir: Path | None = Field(default=None, validation_alias="CRM_SKILL_DIST_DIR")
    skill_autobuild: bool = Field(default=True, validation_alias="CRM_SKILL_AUTOBUILD")
    tenant: str | None = Field(default=None, validation_alias="CRM_TENANT")
    mode: Literal["http", "embedded"] = Field(default="http", validation_alias="CRM_MCP_MODE")
    disabled_modules: list[str] = Field(
        default_factory=list,
        validation_alias="CRM_MCP_DISABLED_MODULES",
    )

    @field_validator("skill_dist_dir", mode="before")
    @classmethod
    def _blank_dist_dir_is_default(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("skill_autobuild", mode="before")
    @classmethod
    def _blank_autobuild_is_default(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return True
        return value

    @field_validator("disabled_modules", mode="before")
    @classmethod
    def _parse_disabled_modules(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return []
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @property
    def resolved_skill_dist_dir(self) -> Path:
        base = self.skill_dist_dir or DEFAULT_SKILL_DIST_DIR
        return base if base.is_absolute() else (REPO_ROOT / base).resolve()

    @property
    def api_key(self) -> str:
        if self.mcp_api_key is None:
            return ""
        return self.mcp_api_key.get_secret_value().strip()

    def require_api_key(self) -> str:
        key = self.api_key
        if not key:
            raise MissingApiKey(
                "Переменная CRM_MCP_API_KEY не задана или пуста: сервер MCP не может стартовать. "
                "Заполните её в корневом .env (значение не выводится в лог).",
            )
        return key
