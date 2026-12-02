"""Database engine, session factory and low-level invariants."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql import Delete, Update

from .errors import AuditLogImmutableError

AUDIT_TABLE_NAME = "audit_log"


class Base(DeclarativeBase):
    pass


def _json_serializer(value: Any) -> str:
    """Keep non-ASCII text readable so SQL-based search works on SQLite too."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def create_engine_for_url(url: str, *, echo: bool = False) -> Engine:
    """Build an engine that behaves the same for SQLite (tests) and Postgres (prod)."""
    kwargs: dict[str, Any] = {
        "echo": echo,
        "future": True,
        "json_serializer": _json_serializer,
        "json_deserializer": json.loads,
    }
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url.rstrip("/") in {"sqlite:", "sqlite+pysqlite:"}:
            kwargs["poolclass"] = StaticPool

    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_connection)
    event.listen(engine, "before_execute", _block_audit_mutations)
    return engine


def _unicode_lower(value: Any) -> Any:
    """SQLite ``lower()`` only folds ASCII; this helper folds Unicode too."""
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


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
    finally:
        session.close()
