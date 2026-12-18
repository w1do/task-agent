from __future__ import annotations

from typing import Any

from crm_core.config import BACKEND_DIR, Settings, normalize_database_url

DEFAULT_POSTGRESQL = "postgresql+psycopg://crm:crm@localhost:5432/crm"


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "secret_key": "test-secret-key-0123456789",
        "superadmin_email": "admin@example.com",
        "superadmin_password": "superadmin-pass",
        "mcp_api_key": "test-agent-key-0123456789",
    }
    values.update(overrides)
    return Settings(**values)


def test_default_database_url_points_to_postgresql() -> None:
    settings = _settings()
    assert settings.database_url == DEFAULT_POSTGRESQL


def test_sqlite_requires_explicit_database_url() -> None:
    settings = _settings(database_url="sqlite:///dev.db")
    assert settings.database_url == "sqlite:///dev.db"


def test_database_url_is_read_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://custom:pass@db:5432/crm")
    settings = _settings()
    assert settings.database_url == "postgresql+psycopg://custom:pass@db:5432/crm"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///relative.db")
    settings = _settings()
    assert settings.database_url == "sqlite:///relative.db"


def test_relative_sqlite_url_is_resolved_from_backend() -> None:
    normalized = normalize_database_url("sqlite:///relative.db")
    assert normalized == f"sqlite:///{(BACKEND_DIR / 'relative.db').as_posix()}"
    assert normalize_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    assert normalize_database_url(DEFAULT_POSTGRESQL) == DEFAULT_POSTGRESQL
