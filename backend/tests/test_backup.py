from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from helpers import (
    audit_entries,
    build_app,
    insert_record,
    list_records,
    login,
    make_collection,
    make_settings,
)
from sqlalchemy import make_url

from alembic import command
from crm_core.config import BACKEND_DIR, Settings
from crm_core.errors import ConfirmationRequired, ValidationError
from crm_core.services import audit
from crm_core.services import backup as backup_service


def test_create_backup_writes_archive_metadata_and_audit(
    client: TestClient,
    settings: Settings,
    admin_headers: dict[str, str],
) -> None:
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201

    info = backup_service.create_backup(settings)

    assert info.kind == "sqlite"
    assert info.size > 0
    assert len(info.sha256) == 64
    archive = settings.resolved_backup_dir / f"{info.id}.backup"
    meta = settings.resolved_backup_dir / f"{info.id}.meta.json"
    assert archive.is_file()
    assert meta.is_file()
    assert [item.id for item in backup_service.list_backups(settings)] == [info.id]
    entries = audit_entries(client, operation="backup.create", headers=admin_headers)
    assert entries
    assert entries[0]["target"] == f"backup:{info.id}"
    assert entries[0]["details"]["backup"]["sha256"] == info.sha256


def test_rotation_keeps_configured_number_of_backups(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, name="rotation.db", backup_keep=2)
    app = build_app(settings)
    with TestClient(app) as client:
        make_collection(client, slug="clients", name="Клиенты")
        first = backup_service.create_backup(settings)
        time.sleep(0.002)
        second = backup_service.create_backup(settings)
        time.sleep(0.002)
        third = backup_service.create_backup(settings)

    listed = [item.id for item in backup_service.list_backups(settings)]
    assert listed == [third.id, second.id]
    assert first.id not in listed
    assert not (settings.resolved_backup_dir / f"{first.id}.backup").exists()
    assert not (settings.resolved_backup_dir / f"{first.id}.meta.json").exists()


def test_restore_requires_confirmation_and_restores_data(
    client: TestClient,
    settings: Settings,
) -> None:
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201
    info = backup_service.create_backup(settings)
    assert insert_record(client, "clients", {"title": "Борис"}).status_code == 201
    assert len(list_records(client, "clients")["items"]) == 2

    with pytest.raises(ConfirmationRequired):
        backup_service.restore_backup(settings, info.id)
    assert len(list_records(client, "clients")["items"]) == 2

    restored = backup_service.restore_backup(
        settings,
        info.id,
        confirm=True,
        actor=audit.Actor(actor_type="agent", actor_id="agent"),
    )
    assert restored.id == info.id
    items = list_records(client, "clients")["items"]
    assert [item["data"]["title"] for item in items] == ["Анна"]
    restored_audit = audit_entries(client, operation="backup.restore")
    assert restored_audit
    assert restored_audit[0]["actor_type"] == "agent"
    assert restored_audit[0]["target"] == f"backup:{info.id}"


def test_verify_backup_reports_table_counts(client: TestClient, settings: Settings) -> None:
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201
    info = backup_service.create_backup(settings)

    result = backup_service.verify_backup(settings, info.id)

    assert result["id"] == info.id
    assert result["ok"] is True
    assert result["kind"] == "sqlite"
    assert result["table_counts"]["records"] == 1
    assert result["table_counts"]["collections"] == 1
    assert result["alembic_version"] is None


def test_verify_checks_alembic_head(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(tmp_path, name="migrated.db")
    monkeypatch.setenv("DATABASE_URL", settings.database_url)
    command.upgrade(AlembicConfig(str(BACKEND_DIR / "alembic.ini")), "head")
    app = build_app(settings)
    with TestClient(app) as client:
        make_collection(client, slug="clients", name="Клиенты")
        assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201
        info = backup_service.create_backup(settings)
        result = backup_service.verify_backup(settings, info.id)

    assert result["ok"] is True
    assert result["alembic_version"] == "0026_views"
    assert result["table_counts"]["alembic_version"] == 1


def test_corrupted_backup_is_rejected(client: TestClient, settings: Settings) -> None:
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201
    info = backup_service.create_backup(settings)
    archive = settings.resolved_backup_dir / f"{info.id}.backup"
    archive.write_bytes(archive.read_bytes() + b"corrupted")

    with pytest.raises(ValidationError) as verify_error:
        backup_service.verify_backup(settings, info.id)
    assert "контрольная сумма" in verify_error.value.message
    with pytest.raises(ValidationError):
        backup_service.restore_backup(settings, info.id, confirm=True)
    assert len(list_records(client, "clients")["items"]) == 1


def test_encrypted_backup_roundtrip(client: TestClient, tmp_path: Path) -> None:
    key = Fernet.generate_key().decode()
    settings = make_settings(tmp_path, backup_encryption_key=key)
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201

    info = backup_service.create_backup(settings)

    archive = settings.resolved_backup_dir / f"{info.id}.backup"
    assert not archive.read_bytes().startswith(b"SQLite format 3")
    assert backup_service.verify_backup(settings, info.id)["ok"] is True
    without_key = make_settings(tmp_path)
    with pytest.raises(ValidationError):
        backup_service.verify_backup(without_key, info.id)
    assert backup_service.restore_backup(settings, info.id, confirm=True).id == info.id
    assert len(list_records(client, "clients")["items"]) == 1


def test_backup_api_superadmin_and_restore_confirmation(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    make_collection(client, slug="clients", name="Клиенты")
    assert insert_record(client, "clients", {"title": "Анна"}).status_code == 201
    created = client.post("/api/backups", headers=admin_headers)
    assert created.status_code == 201, created.text
    backup_id = created.json()["id"]
    listed = client.get("/api/backups", headers=admin_headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [backup_id]
    verified = client.post(f"/api/backups/{backup_id}/verify", headers=admin_headers)
    assert verified.status_code == 200
    assert verified.json()["ok"] is True

    client.post(
        "/api/users",
        json={"email": "user@example.com", "password": "user-pass"},
        headers=admin_headers,
    )
    user_headers = login(client, "user@example.com", "user-pass")
    assert client.get("/api/backups", headers=user_headers).status_code == 403
    denied = client.post(
        f"/api/backups/{backup_id}/restore",
        json={"confirm": True},
        headers=user_headers,
    )
    assert denied.status_code == 403

    assert insert_record(client, "clients", {"title": "Борис"}).status_code == 201
    unconfirmed = client.post(
        f"/api/backups/{backup_id}/restore",
        json={"confirm": False},
        headers=admin_headers,
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert len(list_records(client, "clients")["items"]) == 2
    restored = client.post(
        f"/api/backups/{backup_id}/restore",
        json={"confirm": True},
        headers=admin_headers,
    )
    assert restored.status_code == 200, restored.text
    assert [item["data"]["title"] for item in list_records(client, "clients")["items"]] == ["Анна"]


def _postgres_database_url() -> str | None:
    for name in ("CRM_TEST_DATABASE_URL", "DATABASE_URL"):
        value = os.environ.get(name)
        if not value:
            continue
        try:
            if make_url(value).get_backend_name() != "postgresql":
                continue
        except Exception:
            continue
        return value
    return None


@pytest.mark.pg
@pytest.mark.skipif(
    _postgres_database_url() is None,
    reason="CRM_TEST_DATABASE_URL не указывает на PostgreSQL",
)
def test_postgres_backup_and_verify(tmp_path: Path, pg_url: str) -> None:
    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        pytest.skip("pg_dump/pg_restore недоступны")
    settings = make_settings(tmp_path, name="postgres.db").model_copy(
        update={"database_url": pg_url},
    )
    info = backup_service.create_backup(settings)
    assert info.kind == "postgresql"
    assert backup_service.verify_backup(settings, info.id)["ok"] is True
