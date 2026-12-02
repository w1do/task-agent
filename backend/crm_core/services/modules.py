"""Field module registry service: persistence and API payloads."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import CORE_VERSION
from ..context import AppContext
from ..errors import ModuleRejected, NotFound
from ..fields.registry import FieldModule, ModuleRegistry
from ..models import ModuleRegistration


def sync_registrations(session: Session, registry: ModuleRegistry) -> list[ModuleRegistration]:
    """Mirror the loaded catalog into ``module_registrations`` (idempotent)."""
    existing = {row.name: row for row in session.scalars(select(ModuleRegistration)).all()}
    rows: list[ModuleRegistration] = []
    for module in registry.all_modules():
        row = existing.get(module.name)
        if row is None:
            row = ModuleRegistration(name=module.name)
            session.add(row)
        row.version = module.version
        row.status = module.status
        row.error = module.error
        row.manifest = module.manifest.model_dump() if module.manifest else None
        row.path = str(module.path)
        rows.append(row)
    session.commit()
    return rows


def rescan(ctx: AppContext, session: Session) -> list[ModuleRegistration]:
    ctx.registry.load(ctx.settings.resolved_field_modules_dir)
    return sync_registrations(session, ctx.registry)


def register_one(ctx: AppContext, session: Session, name: str) -> dict[str, Any]:
    """Reload the catalog from disk and report the status of one module."""
    directory = ctx.settings.resolved_field_modules_dir / name
    ctx.registry.load(ctx.settings.resolved_field_modules_dir)
    module = ctx.registry.get(name)
    if module is None:
        raise NotFound(
            f"Модуль поля «{name}» не найден в каталоге {directory}",
            details={"module": name},
        )
    sync_registrations(session, ctx.registry)
    if module.status != "active":
        raise ModuleRejected(
            f"Модуль поля «{name}» отклонён",
            details={"module": name, "error": module.error},
        )
    return module.describe()


def list_payload(registry: ModuleRegistry) -> dict[str, Any]:
    modules = [module.describe() for module in registry.all_modules()]
    return {
        "core_version": CORE_VERSION,
        "modules": modules,
        "active": [module["name"] for module in modules if module["status"] == "active"],
        "rejected": [
            {"name": module["name"], "error": module["error"]}
            for module in modules
            if module["status"] != "active"
        ],
    }


def describe(module: FieldModule) -> dict[str, Any]:
    return module.describe()


def registrations_payload(session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(select(ModuleRegistration).order_by(ModuleRegistration.name)).all()
    return [
        {
            "name": row.name,
            "version": row.version,
            "status": row.status,
            "error": row.error,
            "path": row.path,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]
