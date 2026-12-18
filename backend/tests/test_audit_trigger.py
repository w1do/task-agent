from __future__ import annotations

from pathlib import Path

import pytest
from helpers import build_app, make_collection, make_settings
from pg_helpers import upgrade_db
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from crm_core.db import create_sync_engine_for_url


def _read_reason(database_url: str, entry_id: int) -> str | None:
    engine = create_sync_engine_for_url(database_url)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT reason FROM audit_log WHERE id = :entry_id"),
                {"entry_id": entry_id},
            ).first()
            if row is None:
                return "missing"
            return None if row[0] is None else str(row[0])
    finally:
        engine.dispose()


def _audit_id(database_url: str) -> int:
    engine = create_sync_engine_for_url(database_url)
    try:
        with engine.connect() as connection:
            row = connection.execute(text("SELECT id FROM audit_log ORDER BY id LIMIT 1")).first()
            assert row is not None
            return int(row[0])
    finally:
        engine.dispose()


def _execute(database_url: str, statement: str, entry_id: int) -> None:
    engine = create_sync_engine_for_url(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text(statement), {"entry_id": entry_id})
    finally:
        engine.dispose()


def test_sqlite_audit_triggers_block_raw_update_and_delete(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, name="audit-trigger.db")
    app = build_app(settings)
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        make_collection(client, slug="deals", name="Сделки")
    entry_id = _audit_id(settings.database_url)

    with pytest.raises(DBAPIError, match="append-only"):
        _execute(
            settings.database_url,
            "UPDATE audit_log SET reason = 'tampered' WHERE id = :entry_id",
            entry_id,
        )
    assert _read_reason(settings.database_url, entry_id) is None

    with pytest.raises(DBAPIError, match="append-only"):
        _execute(settings.database_url, "DELETE FROM audit_log WHERE id = :entry_id", entry_id)
    assert _read_reason(settings.database_url, entry_id) is None


@pytest.mark.pg
def test_postgres_audit_triggers_block_update_delete_and_truncate(pg_url: str) -> None:
    upgrade_db(pg_url)
    engine = create_sync_engine_for_url(pg_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO audit_log "
                    "(ts, actor_type, actor_id, operation, target, result, reason) "
                    "VALUES (CURRENT_TIMESTAMP, 'system', 'test', 'seed', 'seed', 'success', NULL)",
                ),
            )
            entry_id = int(
                connection.execute(text("SELECT id FROM audit_log LIMIT 1")).scalar_one(),
            )

        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE audit_log SET reason = 'tampered' WHERE id = :entry_id"),
                    {"entry_id": entry_id},
                )
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM audit_log WHERE id = :entry_id"),
                    {"entry_id": entry_id},
                )
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(text("TRUNCATE TABLE audit_log"))

        with engine.connect() as connection:
            remaining = connection.execute(
                text("SELECT COUNT(*) FROM audit_log WHERE id = :entry_id"),
                {"entry_id": entry_id},
            ).scalar_one()
            assert remaining == 1
    finally:
        engine.dispose()
