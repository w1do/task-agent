"""Alembic environment wired to the CRM core metadata and DATABASE_URL."""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from crm_core import models  # noqa: E402,F401 - registers metadata
from crm_domain import models as domain_models  # noqa: E402

domain_models.register()
from crm_core.config import normalize_database_url  # noqa: E402
from crm_core.db import Base, to_sync_url  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        return to_sync_url(normalize_database_url(explicit))
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return to_sync_url(normalize_database_url(configured))
    try:
        from crm_core.config import get_settings

        return to_sync_url(normalize_database_url(get_settings().database_url))
    except Exception:  # noqa: BLE001 - alembic must work without full settings
        return f"sqlite:///{(BACKEND_DIR / 'crm.db').as_posix()}"


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
