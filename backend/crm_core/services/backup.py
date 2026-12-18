from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from ..config import BACKEND_DIR, Settings, normalize_database_url
from ..db import create_sync_engine_for_url, create_sync_session_factory
from ..errors import ConfirmationRequired, CrmError, NotFound, ValidationError
from . import audit

BACKUP_SUFFIX = ".backup"
META_SUFFIX = ".meta.json"
BACKUP_ID_CHARS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-")
CRON_RANGES: tuple[tuple[int, int], ...] = (
    (0, 59),
    (0, 23),
    (1, 31),
    (1, 12),
    (0, 7),
)
logger = logging.getLogger("crm_core.backup")


@dataclass(frozen=True)
class BackupInfo:
    id: str
    created_at: datetime
    size: int
    sha256: str
    kind: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "created_at": self.created_at.isoformat(),
            "size": self.size,
            "sha256": self.sha256,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class BackupManifest:
    id: str
    created_at: datetime
    size: int
    sha256: str
    kind: str
    encrypted: bool
    alembic_version: str | None
    table_counts: dict[str, int]

    def info(self) -> BackupInfo:
        return BackupInfo(
            id=self.id,
            created_at=self.created_at,
            size=self.size,
            sha256=self.sha256,
            kind=self.kind,
        )


def create_backup(
    settings: Settings,
    *,
    actor: audit.Actor | None = None,
    session: Session | None = None,
) -> BackupInfo:
    backup_dir = settings.resolved_backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)
    database_url = normalize_database_url(settings.database_url)
    kind = _database_kind(database_url)
    created_at = datetime.now(UTC)
    backup_id = f"{created_at:%Y%m%dT%H%M%S%fZ}-{secrets.token_hex(4)}"
    raw_path = backup_dir / f".{backup_id}.raw"
    staged_path = backup_dir / f".{backup_id}.staged"
    archive_path = _archive_path(backup_dir, backup_id)
    try:
        if kind == "sqlite":
            source_path = _sqlite_path(database_url)
            if not source_path.is_file():
                raise NotFound(
                    "База данных для резервного копирования не найдена",
                    details={"database_url": database_url},
                )
            _sqlite_dump(source_path, raw_path)
            table_counts = _sqlite_counts(raw_path)
            alembic_version = _sqlite_alembic_version(raw_path)
        else:
            pg_url = _psycopg_url(make_url(database_url))
            _pg_dump(pg_url, raw_path)
            table_counts, alembic_version = _postgres_state(pg_url)
        fernet = _fernet(settings)
        encrypted = fernet is not None
        if fernet is not None:
            staged_path.write_bytes(fernet.encrypt(raw_path.read_bytes()))
            staged_path.replace(archive_path)
        else:
            raw_path.replace(archive_path)
        size = archive_path.stat().st_size
        sha256 = _sha256_file(archive_path)
        manifest = BackupManifest(
            id=backup_id,
            created_at=created_at,
            size=size,
            sha256=sha256,
            kind=kind,
            encrypted=encrypted,
            alembic_version=alembic_version,
            table_counts=table_counts,
        )
        _write_manifest(backup_dir, manifest)
        removed = _prune_files(backup_dir, settings.backup_keep)
        _record_audit(
            settings,
            actor=actor,
            session=session,
            operation="backup.create",
            target=f"backup:{backup_id}",
            details={
                "backup": manifest.info().to_dict(),
                "encrypted": encrypted,
                "alembic_version": alembic_version,
                "tables": sorted(table_counts),
                "pruned": removed,
            },
        )
        return manifest.info()
    finally:
        raw_path.unlink(missing_ok=True)
        staged_path.unlink(missing_ok=True)


def list_backups(settings: Settings) -> list[BackupInfo]:
    backup_dir = settings.resolved_backup_dir
    manifests = _iter_manifests(backup_dir)
    return [
        manifest.info()
        for manifest in manifests
        if _archive_path(backup_dir, manifest.id).is_file()
    ]


def prune(
    settings: Settings,
    *,
    actor: audit.Actor | None = None,
    session: Session | None = None,
) -> list[str]:
    backup_dir = settings.resolved_backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)
    removed = _prune_files(backup_dir, settings.backup_keep)
    _record_audit(
        settings,
        actor=actor,
        session=session,
        operation="backup.prune",
        target="backups",
        details={"removed": removed, "keep": settings.backup_keep},
    )
    return removed


def restore_backup(
    settings: Settings,
    backup_id: str,
    *,
    confirm: bool = False,
    actor: audit.Actor | None = None,
    session: Session | None = None,
) -> BackupInfo:
    if not confirm:
        raise ConfirmationRequired(
            "Для восстановления резервной копии требуется confirm=true",
            details={"backup_id": backup_id},
        )
    manifest, archive_path = _verified_manifest(settings, backup_id)
    backup_dir = settings.resolved_backup_dir
    temp_dir = Path(tempfile.mkdtemp(prefix="crm-backup-restore-", dir=backup_dir))
    try:
        raw_path = _materialize_archive(settings, manifest, archive_path, temp_dir)
        database_url = normalize_database_url(settings.database_url)
        current_kind = _database_kind(database_url)
        if manifest.kind != current_kind:
            raise ValidationError(
                "Тип резервной копии не совпадает с текущей базой данных",
                details={"backup_kind": manifest.kind, "database_kind": current_kind},
            )
        if manifest.kind == "sqlite":
            _sqlite_restore(raw_path, _sqlite_path(database_url))
        else:
            _pg_restore(_psycopg_url(make_url(database_url)), raw_path)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    info = manifest.info()
    _record_audit(
        settings,
        actor=actor,
        session=session,
        operation="backup.restore",
        target=f"backup:{backup_id}",
        details={"backup": info.to_dict(), "encrypted": manifest.encrypted},
    )
    return info


def verify_backup(settings: Settings, backup_id: str) -> dict[str, Any]:
    manifest, archive_path = _verified_manifest(settings, backup_id)
    backup_dir = settings.resolved_backup_dir
    temp_dir = Path(tempfile.mkdtemp(prefix="crm-backup-verify-", dir=backup_dir))
    try:
        raw_path = _materialize_archive(settings, manifest, archive_path, temp_dir)
        if manifest.kind == "sqlite":
            restored_path = temp_dir / "restored.db"
            _sqlite_restore(raw_path, restored_path)
            table_counts = _sqlite_counts(restored_path)
            alembic_version = _sqlite_alembic_version(restored_path)
        else:
            table_counts, alembic_version = _verify_postgres(settings, raw_path)
        _check_integrity(manifest, table_counts, alembic_version)
        return {
            "id": manifest.id,
            "ok": True,
            "kind": manifest.kind,
            "sha256": manifest.sha256,
            "table_counts": table_counts,
            "alembic_version": alembic_version,
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


async def run_backup_scheduler(settings: Settings) -> None:
    schedule = _parse_cron(settings.backup_schedule_cron)
    last_slot: datetime | None = None
    while True:
        slot = datetime.now(UTC).replace(second=0, microsecond=0)
        if slot != last_slot and _cron_matches(schedule, slot):
            last_slot = slot
            try:
                await asyncio.to_thread(
                    create_backup,
                    settings,
                    actor=audit.Actor(actor_type="system", actor_id="scheduler"),
                )
            except Exception:
                logger.exception("backup_scheduler_failed")
        await asyncio.sleep(30)


def _database_kind(database_url: str) -> str:
    backend = make_url(database_url).get_backend_name()
    if backend == "sqlite":
        return "sqlite"
    if backend == "postgresql":
        return "postgresql"
    raise ValidationError(
        "Тип базы данных не поддерживается для резервного копирования",
        details={"backend": backend},
    )


def _sqlite_path(database_url: str) -> Path:
    url = make_url(database_url)
    if not url.database or url.database == ":memory:":
        raise ValidationError(
            "Резервное копирование SQLite в памяти невозможно",
            details={"database_url": database_url},
        )
    return Path(url.database)


def _psycopg_url(url: URL) -> URL:
    if url.drivername in {"postgresql", "postgresql+psycopg2", "postgresql+asyncpg"}:
        return url.set(drivername="postgresql+psycopg")
    return url


def _sqlite_dump(source_path: Path, target_path: Path) -> None:
    source_connection = sqlite3.connect(str(source_path))
    try:
        target_connection = sqlite3.connect(str(target_path))
        try:
            source_connection.backup(target_connection)
        finally:
            target_connection.close()
    finally:
        source_connection.close()


def _sqlite_restore(archive_path: Path, target_path: Path) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    source_connection = sqlite3.connect(str(archive_path))
    try:
        target_connection = sqlite3.connect(str(target_path))
        try:
            source_connection.backup(target_connection)
        finally:
            target_connection.close()
    finally:
        source_connection.close()


def _sqlite_counts(database_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    with sqlite3.connect(str(database_path)) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name",
        ).fetchall()
        for row in rows:
            name = str(row[0])
            quoted = '"' + name.replace('"', '""') + '"'
            total = connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()
            counts[name] = int(total[0]) if total is not None else 0
    return counts


def _sqlite_alembic_version(database_path: Path) -> str | None:
    with sqlite3.connect(str(database_path)) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alembic_version'",
        ).fetchone()
        if exists is None:
            return None
        row = connection.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
    return str(row[0]) if row is not None else None


def _pg_connection_args(url: URL) -> list[str]:
    args: list[str] = []
    if url.host:
        args.extend(["--host", url.host])
    if url.port:
        args.extend(["--port", str(url.port)])
    if url.username:
        args.extend(["--username", url.username])
    if url.database:
        args.extend(["--dbname", url.database])
    return args


def _pg_env(url: URL) -> dict[str, str]:
    env = os.environ.copy()
    if url.password is not None:
        env["PGPASSWORD"] = str(url.password)
    return env


def _run_command(command: list[str], env: dict[str, str]) -> None:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
    except OSError as exc:
        raise CrmError(
            f"Команда резервного копирования не запущена: {command[0]}",
            details={"reason": str(exc)},
            code="BACKUP_FAILED",
            status_code=500,
        ) from exc
    if completed.returncode != 0:
        raise CrmError(
            f"Команда резервного копирования завершилась с ошибкой: {command[0]}",
            details={
                "returncode": completed.returncode,
                "stderr": completed.stderr.strip(),
            },
            code="BACKUP_FAILED",
            status_code=500,
        )


def _pg_dump(url: URL, target_path: Path) -> None:
    command = [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(target_path),
        *_pg_connection_args(url),
    ]
    _run_command(command, _pg_env(url))


def _pg_restore(url: URL, archive_path: Path, *, database: str | None = None) -> None:
    target_url = url.set(database=database) if database is not None else url
    command = [
        "pg_restore",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        *_pg_connection_args(target_url),
        str(archive_path),
    ]
    _run_command(command, _pg_env(target_url))


def _postgres_state(url: URL) -> tuple[dict[str, int], str | None]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            table_names = sorted(inspector.get_table_names())
            counts: dict[str, int] = {}
            for table_name in table_names:
                quoted = connection.dialect.identifier_preparer.quote(table_name)
                total = connection.execute(text(f"SELECT COUNT(*) FROM {quoted}")).scalar_one()
                counts[table_name] = int(total)
            alembic_version: str | None = None
            if "alembic_version" in table_names:
                version = connection.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1"),
                ).scalar_one_or_none()
                alembic_version = str(version) if version is not None else None
            return counts, alembic_version
    finally:
        engine.dispose()


def _verify_postgres(settings: Settings, raw_path: Path) -> tuple[dict[str, int], str | None]:
    base_url = _psycopg_url(make_url(normalize_database_url(settings.database_url)))
    temp_database = f"crm_backup_verify_{secrets.token_hex(6)}"
    admin_url = base_url.set(database="postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{temp_database}"'))
        try:
            _pg_restore(base_url, raw_path, database=temp_database)
            return _postgres_state(base_url.set(database=temp_database))
        finally:
            with admin_engine.connect() as connection:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{temp_database}" WITH (FORCE)'))
    finally:
        admin_engine.dispose()


def _fernet(settings: Settings) -> Fernet | None:
    if settings.backup_encryption_key is None:
        return None
    key = settings.backup_encryption_key.get_secret_value().strip()
    if not key:
        return None
    try:
        return Fernet(key.encode("ascii"))
    except ValueError as exc:
        raise ValidationError(
            "Некорректный ключ шифрования резервных копий",
            details={"field": "CRM_BACKUP_ENCRYPTION_KEY"},
        ) from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _archive_path(backup_dir: Path, backup_id: str) -> Path:
    return backup_dir / f"{backup_id}{BACKUP_SUFFIX}"


def _meta_path(backup_dir: Path, backup_id: str) -> Path:
    return backup_dir / f"{backup_id}{META_SUFFIX}"


def _manifest_payload(manifest: BackupManifest) -> dict[str, Any]:
    return {
        "id": manifest.id,
        "created_at": manifest.created_at.isoformat(),
        "size": manifest.size,
        "sha256": manifest.sha256,
        "kind": manifest.kind,
        "encrypted": manifest.encrypted,
        "alembic_version": manifest.alembic_version,
        "table_counts": manifest.table_counts,
    }


def _write_manifest(backup_dir: Path, manifest: BackupManifest) -> None:
    _meta_path(backup_dir, manifest.id).write_text(
        json.dumps(_manifest_payload(manifest), ensure_ascii=False),
        encoding="utf-8",
    )


def _read_manifest(meta_path: Path) -> BackupManifest:
    try:
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("manifest is not an object")
        raw_counts = payload.get("table_counts", {})
        if not isinstance(raw_counts, dict):
            raise ValueError("table_counts is not an object")
        raw_version = payload.get("alembic_version")
        return BackupManifest(
            id=str(payload["id"]),
            created_at=datetime.fromisoformat(str(payload["created_at"])),
            size=int(payload["size"]),
            sha256=str(payload["sha256"]),
            kind=str(payload["kind"]),
            encrypted=bool(payload.get("encrypted", False)),
            alembic_version=str(raw_version) if raw_version is not None else None,
            table_counts={str(key): int(value) for key, value in raw_counts.items()},
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValidationError(
            "Повреждены метаданные резервной копии",
            details={"file": meta_path.name},
        ) from exc


def _iter_manifests(backup_dir: Path) -> list[BackupManifest]:
    if not backup_dir.is_dir():
        return []
    manifests: list[BackupManifest] = []
    for meta_path in sorted(backup_dir.glob(f"*{META_SUFFIX}")):
        try:
            manifests.append(_read_manifest(meta_path))
        except ValidationError:
            continue
    manifests.sort(key=lambda item: (item.created_at, item.id), reverse=True)
    return manifests


def _prune_files(backup_dir: Path, keep: int) -> list[str]:
    removed: list[str] = []
    for manifest in _iter_manifests(backup_dir)[keep:]:
        _archive_path(backup_dir, manifest.id).unlink(missing_ok=True)
        _meta_path(backup_dir, manifest.id).unlink(missing_ok=True)
        removed.append(manifest.id)
    return removed


def _load_manifest(settings: Settings, backup_id: str) -> tuple[BackupManifest, Path]:
    if not backup_id or any(character not in BACKUP_ID_CHARS for character in backup_id):
        raise NotFound("Резервная копия не найдена", details={"backup_id": backup_id})
    backup_dir = settings.resolved_backup_dir
    meta_path = _meta_path(backup_dir, backup_id)
    if not meta_path.is_file():
        raise NotFound("Резервная копия не найдена", details={"backup_id": backup_id})
    manifest = _read_manifest(meta_path)
    if manifest.id != backup_id:
        raise ValidationError(
            "Метаданные резервной копии не соответствуют идентификатору",
            details={"backup_id": backup_id},
        )
    archive_path = _archive_path(backup_dir, backup_id)
    if not archive_path.is_file():
        raise NotFound(
            "Файл резервной копии отсутствует",
            details={"backup_id": backup_id},
        )
    return manifest, archive_path


def _verified_manifest(settings: Settings, backup_id: str) -> tuple[BackupManifest, Path]:
    manifest, archive_path = _load_manifest(settings, backup_id)
    actual_size = archive_path.stat().st_size
    actual_sha256 = _sha256_file(archive_path)
    if manifest.size != actual_size or manifest.sha256 != actual_sha256:
        raise ValidationError(
            "Резервная копия повреждена: контрольная сумма не совпадает",
            details={
                "backup_id": backup_id,
                "expected_sha256": manifest.sha256,
                "actual_sha256": actual_sha256,
                "expected_size": manifest.size,
                "actual_size": actual_size,
            },
        )
    return manifest, archive_path


def _materialize_archive(
    settings: Settings,
    manifest: BackupManifest,
    archive_path: Path,
    temp_dir: Path,
) -> Path:
    if not manifest.encrypted:
        return archive_path
    fernet = _fernet(settings)
    if fernet is None:
        raise ValidationError(
            "Резервная копия зашифрована, но ключ CRM_BACKUP_ENCRYPTION_KEY не задан",
            details={"backup_id": manifest.id},
        )
    try:
        payload = fernet.decrypt(archive_path.read_bytes())
    except InvalidToken as exc:
        raise ValidationError(
            "Не удалось расшифровать резервную копию",
            details={"backup_id": manifest.id},
        ) from exc
    raw_path = temp_dir / f"{manifest.id}.decrypted"
    raw_path.write_bytes(payload)
    return raw_path


def _check_integrity(
    manifest: BackupManifest,
    table_counts: dict[str, int],
    alembic_version: str | None,
) -> None:
    if table_counts != manifest.table_counts:
        raise ValidationError(
            "Счётчики таблиц восстановленной копии не совпадают",
            details={
                "backup_id": manifest.id,
                "expected": manifest.table_counts,
                "actual": table_counts,
            },
        )
    if alembic_version != manifest.alembic_version:
        raise ValidationError(
            "Версия миграций восстановленной копии не совпадает",
            details={
                "backup_id": manifest.id,
                "expected": manifest.alembic_version,
                "actual": alembic_version,
            },
        )
    if alembic_version is not None and alembic_version != _alembic_head():
        raise ValidationError(
            "Восстановленная копия не соответствует head миграций",
            details={
                "backup_id": manifest.id,
                "alembic_version": alembic_version,
                "head": _alembic_head(),
            },
        )


def _alembic_head() -> str | None:
    config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_current_head()


def _record_audit(
    settings: Settings,
    *,
    actor: audit.Actor | None,
    session: Session | None,
    operation: str,
    target: str,
    details: dict[str, Any],
) -> None:
    resolved_actor = actor or audit.SYSTEM_ACTOR
    if session is not None:
        audit.record(
            session,
            actor=resolved_actor,
            operation=operation,
            target=target,
            details=details,
        )
        return
    engine = create_sync_engine_for_url(normalize_database_url(settings.database_url))
    try:
        if not inspect(engine).has_table("audit_log"):
            return
        factory = create_sync_session_factory(engine)
        with factory() as own_session:
            audit.record(
                own_session,
                actor=resolved_actor,
                operation=operation,
                target=target,
                details=details,
            )
            own_session.commit()
    finally:
        engine.dispose()


def _parse_cron_field(expression: str, minimum: int, maximum: int) -> set[int]:
    values: set[int] = set()
    for raw_part in expression.split(","):
        part = raw_part.strip()
        if not part:
            raise ValidationError("Пустое поле расписания", details={"cron": expression})
        base, separator, step_text = part.partition("/")
        step = 1
        if separator:
            try:
                step = int(step_text)
            except ValueError as exc:
                raise ValidationError(
                    "Некорректный шаг расписания",
                    details={"cron": expression},
                ) from exc
            if step <= 0:
                raise ValidationError(
                    "Шаг расписания должен быть положительным",
                    details={"cron": expression},
                )
        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            try:
                start, end = int(start_text), int(end_text)
            except ValueError as exc:
                raise ValidationError(
                    "Некорректный диапазон расписания",
                    details={"cron": expression},
                ) from exc
        else:
            try:
                start = int(base)
            except ValueError as exc:
                raise ValidationError(
                    "Некорректное значение расписания",
                    details={"cron": expression},
                ) from exc
            end = start
        if start < minimum or end > maximum or start > end:
            raise ValidationError(
                "Значение расписания вне допустимого диапазона",
                details={"cron": expression},
            )
        values.update(range(start, end + 1, step))
    return values


def _parse_cron(expression: str) -> tuple[set[int], ...]:
    fields = expression.split()
    if len(fields) != 5:
        raise ValidationError(
            "Расписание должно состоять из пяти полей cron",
            details={"cron": expression},
        )
    parsed = [
        _parse_cron_field(field, minimum, maximum)
        for field, (minimum, maximum) in zip(fields, CRON_RANGES, strict=True)
    ]
    weekdays = {0 if value == 7 else value for value in parsed[4]}
    return (parsed[0], parsed[1], parsed[2], parsed[3], weekdays)


def _cron_matches(schedule: tuple[set[int], ...], moment: datetime) -> bool:
    minutes, hours, days, months, weekdays = schedule
    cron_weekday = (moment.weekday() + 1) % 7
    return (
        moment.minute in minutes
        and moment.hour in hours
        and moment.day in days
        and moment.month in months
        and cron_weekday in weekdays
    )
