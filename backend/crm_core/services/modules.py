from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import CORE_VERSION, Settings
from ..context import AppContext
from ..errors import ConfirmationRequired, ModuleRejected, NotFound
from ..fields.registry import FieldModule, ModuleRegistry
from ..models import ModuleRegistration, ModuleTrust, utcnow


async def trusted_hashes(session: AsyncSession) -> dict[str, tuple[str, str]]:
    rows = (await session.scalars(select(ModuleTrust))).all()
    return {
        row.name: (row.sha256, row.manifest_sha256)
        for row in rows
    }


async def bootstrap_module_trust(
    session: AsyncSession,
    settings: Settings,
) -> list[ModuleTrust]:
    registry = ModuleRegistry()
    candidates = registry.scan_candidates(
        settings.resolved_field_modules_dir,
        allowed_roots=settings.resolved_field_modules_roots,
    )
    existing = {
        row.name: row
        for row in (await session.scalars(select(ModuleTrust))).all()
    }
    trusted: list[ModuleTrust] = []
    for module in candidates:
        if module.sha256 is None or module.manifest_sha256 is None:
            continue
        row = existing.get(module.name)
        if row is None:
            row = ModuleTrust(
                name=module.name,
                sha256=module.sha256,
                manifest_sha256=module.manifest_sha256,
                trusted_by="bootstrap",
                trusted_at=utcnow(),
            )
            session.add(row)
        else:
            row.sha256 = module.sha256
            row.manifest_sha256 = module.manifest_sha256
            row.trusted_by = "bootstrap"
            row.trusted_at = utcnow()
        trusted.append(row)
    await session.flush()
    return trusted


async def load_registry(ctx: AppContext, session: AsyncSession) -> None:
    trusted = await trusted_hashes(session)
    ctx.registry.load(
        ctx.settings.resolved_field_modules_dir,
        trusted_hashes=trusted,
        allowed_roots=ctx.settings.resolved_field_modules_roots,
    )


async def sync_registrations(session: AsyncSession, registry: ModuleRegistry) -> list[ModuleRegistration]:
    existing = {row.name: row for row in (await session.scalars(select(ModuleRegistration))).all()}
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
        row.sha256 = module.sha256
        rows.append(row)
    await session.commit()
    return rows


async def rescan(
    ctx: AppContext,
    session: AsyncSession,
    *,
    confirm: bool = False,
) -> list[ModuleRegistration]:
    if not confirm:
        raise ConfirmationRequired(
            "Пересканирование модулей требует confirm=true",
            details={"operation": "module.rescan", "confirm": False},
        )
    await load_registry(ctx, session)
    return await sync_registrations(session, ctx.registry)


async def register_one(
    ctx: AppContext,
    session: AsyncSession,
    name: str,
    *,
    confirm: bool = False,
) -> dict[str, Any]:
    if not confirm:
        raise ConfirmationRequired(
            "Регистрация модуля требует confirm=true",
            details={"operation": "module.register", "module": name, "confirm": False},
        )
    directory = ctx.settings.resolved_field_modules_dir / name
    await load_registry(ctx, session)
    module = ctx.registry.get(name)
    if module is None:
        raise NotFound(
            f"Модуль поля «{name}» не найден в каталоге {directory}",
            details={"module": name},
        )
    await sync_registrations(session, ctx.registry)
    if module.status == "rejected":
        raise ModuleRejected(
            f"Модуль поля «{name}» отклонён",
            details={"module": name, "error": module.error},
        )
    return module.describe()


async def trust_module(
    ctx: AppContext,
    session: AsyncSession,
    name: str,
    *,
    confirm: bool = False,
    trusted_by: str | None = None,
) -> dict[str, Any]:
    if not confirm:
        raise ConfirmationRequired(
            "Доверие модулю требует confirm=true",
            details={"operation": "module.trust", "module": name, "confirm": False},
        )
    path = ctx.settings.resolved_field_modules_dir / name
    if not path.is_dir():
        raise NotFound(
            f"Модуль поля «{name}» не найден в каталоге {ctx.settings.resolved_field_modules_dir}",
            details={"module": name},
        )
    candidate = ctx.registry.inspect_module_dir(
        path,
        allowed_roots=ctx.settings.resolved_field_modules_roots,
    )
    if candidate.status != "active" or candidate.manifest is None:
        raise ModuleRejected(
            f"Модуль поля «{name}» не прошёл проверку",
            details={"module": name, "error": candidate.error},
        )
    row = await session.scalar(select(ModuleTrust).where(ModuleTrust.name == candidate.name))
    now = utcnow()
    if row is None:
        row = ModuleTrust(
            name=candidate.name,
            sha256=candidate.sha256 or "",
            manifest_sha256=candidate.manifest_sha256 or "",
            trusted_by=trusted_by,
            trusted_at=now,
        )
        session.add(row)
    else:
        row.sha256 = candidate.sha256 or ""
        row.manifest_sha256 = candidate.manifest_sha256 or ""
        row.trusted_by = trusted_by
        row.trusted_at = now
    await session.flush()
    await load_registry(ctx, session)
    await sync_registrations(session, ctx.registry)
    module = ctx.registry.get(candidate.name)
    if module is None:
        raise NotFound(
            f"Модуль поля «{candidate.name}» не найден после подтверждения",
            details={"module": candidate.name},
        )
    if module.status != "active":
        raise ModuleRejected(
            f"Модуль поля «{candidate.name}» отклонён",
            details={"module": candidate.name, "error": module.error},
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


async def registrations_payload(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (await session.scalars(select(ModuleRegistration).order_by(ModuleRegistration.name))).all()
    return [
        {
            "name": row.name,
            "version": row.version,
            "status": row.status,
            "error": row.error,
            "path": row.path,
            "sha256": row.sha256,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]
