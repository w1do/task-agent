"""`crm` command line: bootstrap and catalog export."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from alembic.config import Config

from alembic import command

from .config import BACKEND_DIR, get_settings, normalize_database_url
from .context import AppContext
from .security import Principal
from .services import auth as auth_service
from .services import catalog as catalog_service
from .services import modules as modules_service


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option(
        "sqlalchemy.url",
        normalize_database_url(database_url).replace("%", "%%"),
    )
    return config


def cmd_init(_args: argparse.Namespace) -> int:
    settings = get_settings()
    command.upgrade(_alembic_config(settings.database_url), "head")
    ctx = AppContext.build(settings)
    ctx.registry.load(settings.resolved_field_modules_dir)
    with ctx.session_factory() as session:
        user, created = auth_service.ensure_superadmin(session, settings)
        modules_service.sync_registrations(session, ctx.registry)
    print(f"База данных: {settings.database_url}")
    print(f"Супер-администратор: {user.email} ({'создан' if created else 'уже существует'})")
    active = ", ".join(module.name for module in ctx.registry.active_modules()) or "—"
    print(f"Модули полей: {active}")
    return 0


def cmd_catalog(args: argparse.Namespace) -> int:
    settings = get_settings()
    ctx = AppContext.build(settings)
    ctx.registry.load(settings.resolved_field_modules_dir)
    principal = Principal(actor_type="system", actor_id="cli", is_superadmin=True)
    with ctx.session_factory() as session:
        catalog = catalog_service.build_catalog(session, ctx, principal)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crm", description="CRM Core CLI")
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init", help="применить миграции и создать супер-админа")
    init_parser.set_defaults(func=cmd_init)

    catalog_parser = subparsers.add_parser("catalog", help="выгрузить автокаталог")
    catalog_parser.add_argument("--out", help="путь к файлу (по умолчанию stdout)")
    catalog_parser.add_argument("--format", choices=["json", "md"], default=None)
    catalog_parser.set_defaults(func=cmd_catalog)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
