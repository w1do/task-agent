"""Application configuration loaded from the shared repository ``.env`` file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

CORE_VERSION = "0.1.0"
API_VERSION = "1"

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
ENV_FILE = REPO_ROOT / ".env"


def normalize_database_url(url: str) -> str:
    """Resolve relative SQLite paths against ``backend/`` so cwd does not matter."""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    path = url[len(prefix):]
    if not path or path == ":memory:" or path.startswith("/"):
        return url
    return f"{prefix}{(BACKEND_DIR / path).as_posix()}"


class Settings(BaseSettings):
    """Runtime settings. Secrets are wrapped into ``SecretStr`` and never logged."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = Field(
        default=f"sqlite:///{(BACKEND_DIR / 'crm.db').as_posix()}",
        validation_alias="DATABASE_URL",
    )
    secret_key: SecretStr = Field(validation_alias="CRM_SECRET_KEY")
    superadmin_email: str = Field(validation_alias="CRM_SUPERADMIN_EMAIL")
    superadmin_password: SecretStr = Field(validation_alias="CRM_SUPERADMIN_PASSWORD")
    mcp_api_key: SecretStr = Field(validation_alias="CRM_MCP_API_KEY")
    auto_mode: bool = Field(default=False, validation_alias="CRM_AUTO_MODE")
    field_modules_dir: Path = Field(
        default=Path("../field_modules"),
        validation_alias="CRM_FIELD_MODULES_DIR",
    )
    token_ttl_seconds: int = Field(default=60 * 60 * 12, validation_alias="CRM_TOKEN_TTL_SECONDS")

    @property
    def resolved_field_modules_dir(self) -> Path:
        """Absolute modules directory; relative paths resolve against ``backend/``."""
        path = self.field_modules_dir
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
