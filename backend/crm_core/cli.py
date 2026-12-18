from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from alembic.config import Config

from alembic import command

from .app_modules import build_builtin_registry
from .config import BACKEND_DIR, Settings, get_settings, normalize_database_url
from .context import AppContext
from .db import to_sync_url
from .errors import CrmError
from .models import utcnow
from .modules_registry import serialize_module
from .security import Principal
from .services import api_keys as api_keys_service
from .services import audit
from .services import auth as auth_service
from .services import backup as backup_service
from .services import catalog as catalog_service
from .services import migrations as migrations_service
from .services import modules as modules_service
from .services import records as records_service
from .services import tenants as tenants_service


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option(
        "sqlalchemy.url",
        to_sync_url(normalize_database_url(database_url)).replace("%", "%%"),
    )
    return config


async def _init_context(settings: Settings) -> tuple[str, bool, list[str]]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            user, created = await auth_service.ensure_superadmin(session, settings)
            await api_keys_service.ensure_legacy_key(session, settings)
            await modules_service.bootstrap_module_trust(session, settings)
            await session.commit()
            await modules_service.load_registry(ctx, session)
            await modules_service.sync_registrations(session, ctx.registry)
        active = ", ".join(module.name for module in ctx.registry.active_modules()) or "—"
        return user.email, created, [active]
    finally:
        await ctx.engine.dispose()


def cmd_init(_args: argparse.Namespace) -> int:
    settings = get_settings()
    command.upgrade(_alembic_config(settings.database_url), "head")
    email, created, active_parts = asyncio.run(_init_context(settings))
    print(f"База данных: {settings.database_url}")
    print(f"Супер-администратор: {email} ({'создан' if created else 'уже существует'})")
    print(f"Модули полей: {', '.join(active_parts)}")
    return 0


async def _catalog(settings: Settings) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    principal = Principal(actor_type="system", actor_id="cli", is_superadmin=True)
    try:
        async with ctx.session_factory() as session:
            await modules_service.load_registry(ctx, session)
            return await catalog_service.build_catalog(session, ctx, principal)
    finally:
        await ctx.engine.dispose()


def cmd_catalog(args: argparse.Namespace) -> int:
    settings = get_settings()
    catalog = asyncio.run(_catalog(settings))
    output_format = args.format or ("md" if str(args.out or "").endswith(".md") else "json")
    if output_format == "md":
        text = catalog_service.render_markdown(catalog)
    else:
        text = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Каталог записан: {args.out}")
    else:
        print(text, end="")
    return 0


def _cli_actor() -> audit.Actor:
    return audit.Actor(actor_type="system", actor_id="cli")


def _emit_backup_result(action: Callable[[], Any]) -> int:
    try:
        payload = action()
    except CrmError as exc:
        print(json.dumps(exc.to_payload(), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


async def _records_migrate(settings: Settings, collection: str | None) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            return await records_service.migrate_records(session, collection)
    finally:
        await ctx.engine.dispose()


def cmd_records_migrate(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        payload = asyncio.run(_records_migrate(settings, args.collection))
    except CrmError as exc:
        print(json.dumps(exc.to_payload(), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


async def _migrations_list(settings: Settings, args: argparse.Namespace) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            rows, total = await migrations_service.list_jobs(
                session,
                status=args.status,
                collection_slug=args.collection,
                limit=args.limit,
                offset=args.offset,
            )
            return {
                "items": [migrations_service.serialize_job(job) for job in rows],
                "total": total,
            }
    finally:
        await ctx.engine.dispose()


def cmd_migrations_list(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        payload = asyncio.run(_migrations_list(settings, args))
    except CrmError as exc:
        print(json.dumps(exc.to_payload(), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


async def _migrations_run(settings: Settings, job_id: int | None) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            await modules_service.load_registry(ctx, session)
        results = await migrations_service.run_pending(ctx, job_id)
        return {"items": results, "total": len(results)}
    finally:
        await ctx.engine.dispose()


def cmd_migrations_run(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        payload = asyncio.run(_migrations_run(settings, args.job))
    except CrmError as exc:
        print(json.dumps(exc.to_payload(), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_backup_create(_args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(
        lambda: backup_service.create_backup(settings, actor=_cli_actor()).to_dict(),
    )


def cmd_backup_list(_args: argparse.Namespace) -> int:
    settings = get_settings()
    items = [item.to_dict() for item in backup_service.list_backups(settings)]
    return _emit_backup_result(lambda: {"items": items, "total": len(items)})


def cmd_backup_restore(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(
        lambda: backup_service.restore_backup(
            settings,
            args.backup_id,
            confirm=args.yes,
            actor=_cli_actor(),
        ).to_dict(),
    )


def cmd_backup_verify(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(
        lambda: backup_service.verify_backup(settings, args.backup_id),
    )


def cmd_backup_prune(_args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(
        lambda: {"removed": backup_service.prune(settings, actor=_cli_actor())},
    )


async def _keys_create(settings: Settings, args: argparse.Namespace) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            scopes = [item.strip() for item in args.scopes.split(",") if item.strip()]
            expires_at = (
                utcnow() + timedelta(days=args.expires_days)
                if args.expires_days is not None
                else None
            )
            key, raw_key = await api_keys_service.create_key(
                session,
                name=args.name,
                scopes=scopes,
                created_by="cli",
                expires_at=expires_at,
            )
            audit.record(
                session,
                actor=_cli_actor(),
                operation="key.create",
                target=f"api_key:{key.id}",
                details={
                    "name": key.name,
                    "prefix": key.prefix,
                    "scopes": list(key.scopes),
                },
            )
            await session.commit()
            await session.refresh(key)
            return {**api_keys_service.serialize_key(key), "key": raw_key}
    finally:
        await ctx.engine.dispose()


def cmd_keys_create(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_keys_create(settings, args)))


async def _keys_list(settings: Settings) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            rows = await api_keys_service.list_keys(session)
            return {
                "items": [api_keys_service.serialize_key(row) for row in rows],
                "total": len(rows),
            }
    finally:
        await ctx.engine.dispose()


def cmd_keys_list(_args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_keys_list(settings)))


async def _keys_revoke(settings: Settings, key_id: int) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            key = await api_keys_service.revoke_key(session, key_id)
            audit.record(
                session,
                actor=_cli_actor(),
                operation="key.revoke",
                target=f"api_key:{key.id}",
                details={"name": key.name, "prefix": key.prefix},
            )
            await session.commit()
            await session.refresh(key)
            return api_keys_service.serialize_key(key)
    finally:
        await ctx.engine.dispose()


def cmd_keys_revoke(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_keys_revoke(settings, args.key_id)))


async def _jobs_list(settings: Settings, args: argparse.Namespace) -> dict[str, Any]:
    from crm_domain.task_queue import service as queue_service

    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            return await queue_service.overview(
                session,
                status=args.status,
                kind=args.kind,
                limit=args.limit,
            )
    finally:
        await ctx.engine.dispose()


def cmd_jobs_list(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_jobs_list(settings, args)))


async def _jobs_run_once(settings: Settings) -> dict[str, Any]:
    from crm_domain.task_queue import service as queue_service

    ctx = AppContext.build(settings)
    registry = build_builtin_registry()
    ctx.app_modules = registry.resolve(settings.enabled_modules)
    try:
        job = await queue_service.process_once(ctx)
        return {"processed": job is not None, "job": job}
    finally:
        await ctx.engine.dispose()


def cmd_jobs_run_once(_args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_jobs_run_once(settings)))


def _build_jobs_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    jobs_parser = subparsers.add_parser("jobs", help="фоновая очередь задач")
    jobs_subparsers = jobs_parser.add_subparsers(dest="jobs_command", required=True)
    list_parser = jobs_subparsers.add_parser("list", help="статистика очереди и задачи")
    list_parser.add_argument(
        "--status",
        choices=["queued", "running", "succeeded", "failed", "dead"],
        default=None,
    )
    list_parser.add_argument("--kind", default=None)
    list_parser.add_argument("--limit", type=int, default=50)
    list_parser.set_defaults(func=cmd_jobs_list)
    run_parser = jobs_subparsers.add_parser("run-once", help="выполнить одну задачу из очереди")
    run_parser.set_defaults(func=cmd_jobs_run_once)


def _build_keys_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    keys_parser = subparsers.add_parser("keys", help="scoped-ключи агента")
    keys_subparsers = keys_parser.add_subparsers(dest="keys_command", required=True)
    create_parser = keys_subparsers.add_parser("create", help="выпустить ключ")
    create_parser.add_argument("--name", required=True)
    create_parser.add_argument("--scopes", required=True)
    create_parser.add_argument("--expires-days", type=int, default=None)
    create_parser.set_defaults(func=cmd_keys_create)
    list_parser = keys_subparsers.add_parser("list", help="список ключей")
    list_parser.set_defaults(func=cmd_keys_list)
    revoke_parser = keys_subparsers.add_parser("revoke", help="отозвать ключ")
    revoke_parser.add_argument("key_id", type=int)
    revoke_parser.set_defaults(func=cmd_keys_revoke)


async def _tenants_create(settings: Settings, slug: str, name: str) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            tenant = await tenants_service.create_tenant(session, slug=slug, name=name)
            audit.record(
                session,
                actor=_cli_actor(),
                operation="tenant.create",
                target=f"tenant:{tenant.slug}",
                details={"slug": tenant.slug, "name": tenant.name},
            )
            await session.commit()
            await session.refresh(tenant)
            return tenants_service.serialize_tenant(tenant)
    finally:
        await ctx.engine.dispose()


def cmd_tenants_create(args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(
        lambda: asyncio.run(_tenants_create(settings, args.slug, args.name)),
    )


async def _tenants_list(settings: Settings) -> dict[str, Any]:
    ctx = AppContext.build(settings)
    try:
        async with ctx.session_factory() as session:
            rows = await tenants_service.list_tenants(session)
            return {
                "items": [tenants_service.serialize_tenant(row) for row in rows],
                "total": len(rows),
            }
    finally:
        await ctx.engine.dispose()


def cmd_tenants_list(_args: argparse.Namespace) -> int:
    settings = get_settings()
    return _emit_backup_result(lambda: asyncio.run(_tenants_list(settings)))


def _build_tenants_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    tenants_parser = subparsers.add_parser("tenants", help="тенанты")
    tenants_subparsers = tenants_parser.add_subparsers(dest="tenants_command", required=True)
    create_parser = tenants_subparsers.add_parser("create", help="создать тенант")
    create_parser.add_argument("--slug", required=True)
    create_parser.add_argument("--name", required=True)
    create_parser.set_defaults(func=cmd_tenants_create)
    list_parser = tenants_subparsers.add_parser("list", help="список тенантов")
    list_parser.set_defaults(func=cmd_tenants_list)


def cmd_modules_app_list(_args: argparse.Namespace) -> int:
    settings = get_settings()
    registry = build_builtin_registry()
    active = registry.resolve(settings.enabled_modules)
    payload = {
        "enabled_modules": [module.name for module in active],
        "modules": [serialize_module(module) for module in active],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crm", description="CRM Core CLI")
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init", help="применить миграции и создать супер-админа")
    init_parser.set_defaults(func=cmd_init)

    catalog_parser = subparsers.add_parser("catalog", help="выгрузить автокаталог")
    catalog_parser.add_argument("--out", help="путь к файлу (по умолчанию stdout)")
    catalog_parser.add_argument("--format", choices=["json", "md"], default=None)
    catalog_parser.set_defaults(func=cmd_catalog)

    records_parser = subparsers.add_parser("records", help="операции с записями")
    records_subparsers = records_parser.add_subparsers(dest="records_command", required=True)
    records_migrate_parser = records_subparsers.add_parser(
        "migrate",
        help="перевести записи на актуальную версию схемы коллекций",
    )
    records_migrate_parser.add_argument("--collection", help="слаг одной коллекции")
    records_migrate_parser.set_defaults(func=cmd_records_migrate)

    migrations_parser = subparsers.add_parser("migrations", help="фоновые миграции записей")
    migrations_subparsers = migrations_parser.add_subparsers(
        dest="migrations_command",
        required=True,
    )
    migrations_list_parser = migrations_subparsers.add_parser("list", help="список задач миграции")
    migrations_list_parser.add_argument(
        "--status",
        choices=["pending", "running", "completed", "failed"],
        default=None,
    )
    migrations_list_parser.add_argument("--collection", default=None)
    migrations_list_parser.add_argument("--limit", type=int, default=100)
    migrations_list_parser.add_argument("--offset", type=int, default=0)
    migrations_list_parser.set_defaults(func=cmd_migrations_list)
    migrations_run_parser = migrations_subparsers.add_parser(
        "run",
        help="выполнить задачи миграции синхронно",
    )
    migrations_run_parser.add_argument("--job", type=int, default=None)
    migrations_run_parser.set_defaults(func=cmd_migrations_run)

    backup_parser = subparsers.add_parser("backup", help="резервные копии базы данных")
    backup_subparsers = backup_parser.add_subparsers(dest="backup_command", required=True)

    backup_create_parser = backup_subparsers.add_parser("create", help="создать резервную копию")
    backup_create_parser.set_defaults(func=cmd_backup_create)

    backup_list_parser = backup_subparsers.add_parser("list", help="список резервных копий")
    backup_list_parser.set_defaults(func=cmd_backup_list)

    backup_restore_parser = backup_subparsers.add_parser(
        "restore",
        help="восстановить базу из резервной копии",
    )
    backup_restore_parser.add_argument("backup_id", help="идентификатор резервной копии")
    backup_restore_parser.add_argument("--yes", action="store_true", help="подтвердить восстановление")
    backup_restore_parser.set_defaults(func=cmd_backup_restore)

    backup_verify_parser = backup_subparsers.add_parser("verify", help="проверить резервную копию")
    backup_verify_parser.add_argument("backup_id", help="идентификатор резервной копии")
    backup_verify_parser.set_defaults(func=cmd_backup_verify)

    backup_prune_parser = backup_subparsers.add_parser("prune", help="удалить старые копии")
    backup_prune_parser.set_defaults(func=cmd_backup_prune)
    _build_keys_parser(subparsers)
    _build_tenants_parser(subparsers)
    _build_jobs_parser(subparsers)
    modules_app_parser = subparsers.add_parser(
        "modules-app",
        help="реестр модулей приложения",
    )
    modules_app_subparsers = modules_app_parser.add_subparsers(
        dest="modules_app_command",
        required=True,
    )
    modules_app_list_parser = modules_app_subparsers.add_parser(
        "list",
        help="включённые модули и их возможности",
    )
    modules_app_list_parser.set_defaults(func=cmd_modules_app_list)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
