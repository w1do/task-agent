from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool
from sqlalchemy.sql import Delete, Update

from .errors import AuditLogImmutableError

AUDIT_TABLE_NAME = "audit_log"


class Base(DeclarativeBase):
    pass


def _json_serializer(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def to_async_url(url: str) -> str:
    if url.startswith("sqlite+aiosqlite://"):
        return url
    if url.startswith("sqlite+pysqlite://"):
        return "sqlite+aiosqlite://" + url[len("sqlite+pysqlite://"):]
    if url.startswith("sqlite://"):
        return "sqlite+aiosqlite://" + url[len("sqlite://"):]
    if url.startswith("postgresql+asyncpg://"):
        return url
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


def to_sync_url(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgresql+psycopg2://"):
        return "postgresql+psycopg://" + url[len("postgresql+psycopg2://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    if url.startswith("sqlite+aiosqlite://"):
        return "sqlite://" + url[len("sqlite+aiosqlite://"):]
    if url.startswith("sqlite+pysqlite://"):
        return "sqlite://" + url[len("sqlite+pysqlite://"):]
    return url


def _sqlite_memory(url: str) -> bool:
    return ":memory:" in url or url.rstrip("/") in {"sqlite:", "sqlite+pysqlite:", "sqlite+aiosqlite:"}


def _engine_kwargs(url: str, *, echo: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "echo": echo,
        "json_serializer": _json_serializer,
        "json_deserializer": json.loads,
    }
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool if _sqlite_memory(url) else NullPool
    return kwargs


def create_async_engine_for_url(url: str, *, echo: bool = False) -> AsyncEngine:
    async_url = to_async_url(url)
    engine = create_async_engine(async_url, **_engine_kwargs(async_url, echo=echo))
    if async_url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _configure_sqlite_connection)
    event.listen(engine.sync_engine, "before_execute", _block_audit_mutations)
    return engine


def create_sync_engine_for_url(url: str, *, echo: bool = False) -> Engine:
    sync_url = to_sync_url(url)
    engine = create_engine(sync_url, future=True, **_engine_kwargs(sync_url, echo=echo))
    if sync_url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_connection)
    event.listen(engine, "before_execute", _block_audit_mutations)
    return engine


def _unicode_lower(value: Any) -> Any:
    return value.lower() if isinstance(value, str) else value


def _configure_sqlite_connection(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
    dbapi_connection.create_function("crm_lower", 1, _unicode_lower, deterministic=True)


def _block_audit_mutations(
    _conn: Connection,
    clauseelement: Any,
    _multiparams: Any,
    _params: Any,
    _execution_options: Any,
) -> None:
    if isinstance(clauseelement, (Update, Delete)):
        table = getattr(clauseelement, "table", None)
        if table is not None and getattr(table, "name", None) == AUDIT_TABLE_NAME:
            raise AuditLogImmutableError(
                message=f"UPDATE/DELETE запрещены для таблицы {AUDIT_TABLE_NAME}",
            )


async def create_schema(engine: AsyncEngine) -> None:
    from crm_domain import models as domain_models

    domain_models.register()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.execute(
            text(
                "INSERT INTO tenants (id, slug, name, created_at) "
                "SELECT 1, 'default', 'Default', CURRENT_TIMESTAMP "
                "WHERE NOT EXISTS (SELECT 1 FROM tenants WHERE id = 1)",
            ),
        )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def create_sync_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
