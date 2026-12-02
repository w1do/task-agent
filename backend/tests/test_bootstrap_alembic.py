"""Superadmin bootstrap and the initial Alembic migration."""

from __future__ import annotations

from alembic.config import Config
from sqlalchemy import create_engine, func, inspect, select

from alembic import command
from crm_core.config import BACKEND_DIR
from crm_core.context import AppContext
from crm_core.db import Base
from crm_core.models import User
from crm_core.services import auth as auth_service

EXPECTED_TABLES = {
    "collections",
    "fields",
    "collection_versions",
    "menu_items",
    "records",
    "users",
    "collection_permissions",
    "drafts",
    "audit_log",
    "module_registrations",
    "settings",
}


def test_superadmin_bootstrap_is_idempotent(settings):
    ctx = AppContext.build(settings)
    Base.metadata.create_all(ctx.engine)
    try:
        with ctx.session_factory() as session:
            user, created = auth_service.ensure_superadmin(session, settings)
            assert created is True
            same_user, created_again = auth_service.ensure_superadmin(session, settings)
            assert created_again is False
            assert same_user.id == user.id
        with ctx.session_factory() as session:
            assert session.scalar(select(func.count()).select_from(User)) == 1
    finally:
        ctx.engine.dispose()


def test_alembic_upgrade_head_on_clean_sqlite(tmp_path, monkeypatch):
    db_path = tmp_path / "alembic.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert EXPECTED_TABLES <= tables
    assert "alembic_version" in tables
