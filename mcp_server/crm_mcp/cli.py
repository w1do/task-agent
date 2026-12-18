from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import uvicorn

from .app import CrmServer, build_server
from .config import REPO_ROOT, MissingApiKey, Settings
from .core_client import CoreStatus
from .mcp_doc import render_mcp_markdown
from .service import build_service
from .skill.build import BuildResult, build_package
from .skill.check import CheckResult, check_package
from .skill.compat import SkillError
from .skill.install import InstallResult, install_package
from .version import SERVER_VERSION, SUPPORTED_CORE

logger = logging.getLogger("crm_mcp")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crm-mcp", description="MCP-сервер data-driven ЦРМ")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="Запустить MCP-сервер")
    serve.add_argument("--stdio", action="store_true", help="Транспорт stdio вместо streamable HTTP")
    serve.add_argument("--host", default=None, help="Хост HTTP-транспорта (по умолчанию CRM_MCP_HOST)")
    serve.add_argument("--port", type=int, default=None, help="Порт HTTP-транспорта (CRM_MCP_PORT)")

    list_tools = subparsers.add_parser("list-tools", help="Машиночитаемый список MCP-tools")
    list_tools.add_argument("--json", action="store_true", dest="as_json", help="Вывод в JSON")

    skill = subparsers.add_parser("skill", help="Skill-пакет агента: сборка, установка, проверка")
    skill_commands = skill.add_subparsers(dest="skill_command", required=True)

    skill_build = skill_commands.add_parser("build", help="Собрать пакет из метаданных ядра и сервера")
    skill_build.add_argument(
        "--out",
        default=None,
        help="Каталог пакета (по умолчанию CRM_SKILL_DIST_DIR/crm-agent или <repo>/dist/skill/crm-agent)",
    )

    skill_install = skill_commands.add_parser("install", help="Установить или обновить пакет для агента")
    skill_install.add_argument("--agent", choices=["claude-code", "codex", "dir"], required=True)
    skill_install.add_argument("--scope", choices=["user", "project"], default="user")
    skill_install.add_argument("--dest", default=None, help="Каталог установки для --agent dir")

    skill_check = skill_commands.add_parser("check", help="Проверить совместимость пакета с сервером")
    skill_check.add_argument(
        "--path",
        default=None,
        help="Каталог пакета (по умолчанию CRM_SKILL_DIST_DIR/crm-agent или <repo>/dist/skill/crm-agent)",
    )

    docs = subparsers.add_parser("docs", help="Документация MCP из реестра инструментов")
    docs_commands = docs.add_subparsers(dest="docs_command", required=True)
    docs_generate = docs_commands.add_parser("generate", help="Сгенерировать MCP.md")
    docs_generate.add_argument(
        "--out",
        default=None,
        help="Файл MCP.md (по умолчанию <repo>/MCP.md)",
    )

    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    if args.command == "skill":
        return _skill(args)
    if args.command == "docs":
        return _docs(args)
    return _list_tools(args)


def _load_settings() -> Settings | None:
    settings = Settings()
    try:
        settings.require_api_key()
    except MissingApiKey as exc:
        print(f"crm-mcp: {exc}", file=sys.stderr)
        return None
    return settings


async def _with_server[T](settings: Settings, action: Callable[[CrmServer], Awaitable[T]]) -> T:
    server = build_server(settings)
    try:
        return await action(server)
    finally:
        await server.aclose()


async def _probe_core(settings: Settings) -> CoreStatus:
    service = build_service(settings)
    try:
        return await service.probe()
    finally:
        await service.aclose()


def _report_core_state(status: CoreStatus) -> None:
    if status.reachable and status.compatible:
        logger.info(
            "Ядро ЦРМ %s совместимо с сервером MCP (поддерживается %s)",
            status.version,
            SUPPORTED_CORE,
        )
    elif status.reachable:
        logger.error(
            "Несовместимая версия ядра ЦРМ %s: поддерживается %s. /health и tools вернут VERSION_MISMATCH.",
            status.version,
            SUPPORTED_CORE,
        )
    else:
        logger.warning(
            "Ядро ЦРМ недоступно (%s): /health вернёт degraded, tools — CORE_UNAVAILABLE",
            status.error,
        )


def _rebuild_skill_package(settings: Settings) -> None:
    if not settings.skill_autobuild:
        logger.info("Автосборка skill-пакета отключена (CRM_SKILL_AUTOBUILD)")
        return
    try:
        result = asyncio.run(_with_server(settings, build_package))
    except Exception as exc:  # noqa: BLE001 - пересборка пакета не должна ронять сервер
        logger.warning("Не удалось пересобрать skill-пакет при старте: %s", exc)
        return
    logger.info(
        "Skill-пакет пересобран: %s (hash %s)", result.out_dir, result.content_hash[:12]
    )


def _serve(args: argparse.Namespace) -> int:
    settings = _load_settings()
    if settings is None:
        return 2
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    _report_core_state(asyncio.run(_probe_core(settings)))
    _rebuild_skill_package(settings)
    server = build_server(settings)
    if args.stdio:
        server.mcp.run(transport="stdio")
        return 0
    app = server.protected_app(settings.require_api_key())
    host = args.host or settings.host
    port = args.port or settings.port
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


async def _collect_tools() -> dict[str, Any]:
    server = build_server(Settings())
    try:
        tools = await server.mcp.list_tools()
    finally:
        await server.aclose()
    return {
        "name": "crm-mcp",
        "version": SERVER_VERSION,
        "supported_core": SUPPORTED_CORE,
        "tools": [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.inputSchema,
            }
            for tool in tools
        ],
    }


def _list_tools(args: argparse.Namespace) -> int:
    manifest = asyncio.run(_collect_tools())
    if args.as_json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    print(
        f"crm-mcp {manifest['version']} · совместимое ядро {manifest['supported_core']} · "
        f"tools: {len(manifest['tools'])}",
    )
    for tool in manifest["tools"]:
        print(f"- {tool['name']}: {tool['description']}")
    return 0


def _skill(args: argparse.Namespace) -> int:
    settings = _load_settings()
    if settings is None:
        return 2
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    try:
        if args.skill_command == "build":
            built = asyncio.run(
                _with_server(settings, lambda server: build_package(server, out_dir=args.out)),
            )
            _print_build(built)
            return 0
        if args.skill_command == "install":
            installed = asyncio.run(
                _with_server(
                    settings,
                    lambda server: install_package(
                        server,
                        agent=args.agent,
                        scope=args.scope,
                        dest=args.dest,
                    ),
                ),
            )
            _print_install(installed)
            return 0
        checked = asyncio.run(check_package(settings, args.path))
        _print_check(checked)
        return checked.exit_code
    except SkillError as exc:
        print(json.dumps(exc.to_payload(), ensure_ascii=False))
        return exc.exit_code


def _print_build(result: BuildResult) -> None:
    print(f"Skill-пакет собран: {result.out_dir}")
    print(
        f"skill {result.skill_version} · ядро {result.core_version} · "
        f"tools {len(result.manifest['tools'])} · hash {result.content_hash[:12]}",
    )


def _print_install(result: InstallResult) -> None:
    state = "обновлён" if result.updated else "установлен"
    print(f"Skill-пакет {state}: {result.path}")
    print(
        f"{result.agent} ({result.scope}) · версия: {result.version_change} · "
        f"hash {result.content_hash[:12]}",
    )


def _print_check(result: CheckResult) -> None:
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))


async def _render_docs() -> str:
    server = build_server(Settings(mcp_api_key=None, mode="http"))
    try:
        tools = await server.mcp.list_tools()
    finally:
        await server.aclose()
    return render_mcp_markdown(tools)


def _docs(args: argparse.Namespace) -> int:
    try:
        text = asyncio.run(_render_docs())
    except ValueError as exc:
        print(f"crm-mcp: {exc}", file=sys.stderr)
        return 1
    target = Path(args.out).expanduser() if args.out else REPO_ROOT / "MCP.md"
    target.write_text(text, encoding="utf-8")
    print(f"MCP.md сгенерирован: {target}")
    return 0
