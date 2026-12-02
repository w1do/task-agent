"""MCP server settings loaded from the shared repository ``.env`` file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
    """Raised on startup when ``CRM_MCP_API_KEY`` is absent or empty."""


class Settings(BaseSettings):
    """Runtime settings. The agent key is wrapped into ``SecretStr`` and never logged."""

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

    @field_validator("skill_dist_dir", mode="before")
    @classmethod
    def _blank_dist_dir_is_default(cls, value: Any) -> Any:
        """Пустая переменная (``CRM_SKILL_DIST_DIR=``) означает значение по умолчанию."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("skill_autobuild", mode="before")
    @classmethod
    def _blank_autobuild_is_default(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return True
        return value

    @property
    def resolved_skill_dist_dir(self) -> Path:
        """Корень сборки skill-пакета: ``CRM_SKILL_DIST_DIR`` или ``<repo>/dist/skill``."""
        base = self.skill_dist_dir or DEFAULT_SKILL_DIST_DIR
        return base if base.is_absolute() else (REPO_ROOT / base).resolve()

    @property
    def api_key(self) -> str:
        """The agent key or an empty string; empty values are treated as missing."""
        if self.mcp_api_key is None:
            return ""
        return self.mcp_api_key.get_secret_value().strip()

    def require_api_key(self) -> str:
        """Return the agent key or fail loudly without echoing any secret."""
        key = self.api_key
        if not key:
            raise MissingApiKey(
                "Переменная CRM_MCP_API_KEY не задана или пуста: сервер MCP не может стартовать. "
                "Заполните её в корневом .env (значение не выводится в лог).",
            )
        return key
