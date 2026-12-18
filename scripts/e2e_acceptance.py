#!/usr/bin/env python3
"""E2E-приёмка DoD (OpenSpec 8.1–8.9) для ЦРМ, MCP-сервера и skill-пакета.

Запуск:
    cd mcp_server && uv run python ../scripts/e2e_acceptance.py

Сценарий сам поднимает ядро (8011) и MCP-сервер (8866) на временной SQLite и временной
копии ``field_modules``, передаёт ENV в subprocess, не трогает ``backend/crm.db``,
реальные ``~/.claude`` и ``~/.codex``, и гасит процессы в ``finally``.

Каждый шаг печатает PASS/FAIL с причиной; exit 0 — только если все шаги PASS.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import importlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
MCP_DIR = REPO_ROOT / "mcp_server"
FIELD_MODULES_DIR = REPO_ROOT / "field_modules"
DIST_DIR = REPO_ROOT / "dist"

CORE_PORT = 8011
MCP_PORT = 8866
NARROW_MCP_PORT = 8867
CORE_URL = f"http://127.0.0.1:{CORE_PORT}"
MCP_URL = f"http://127.0.0.1:{MCP_PORT}/mcp"
MCP_HEALTH_URL = f"http://127.0.0.1:{MCP_PORT}/health"

SUPERADMIN_EMAIL = "e2e-admin@example.com"
SUPERADMIN_PASSWORD = "e2e-superadmin-password"
AGENT_KEY = "e2e-agent-key-0123456789"
USER_EMAIL = "e2e-user@example.com"
USER_PASSWORD = "e2e-user-password"
SCHEMA_PROMPT = "Сделки: название, сумма, статус, телефон клиента"
NEW_MODULE = "email_test"
SOURCE_DIRS = ("backend/crm_core", "mcp_server/crm_mcp", "field_modules")
SOURCE_SUFFIXES = {".py", ".json", ".toml", ".ini", ".md"}

INITIALIZE_REQUEST: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "e2e-acceptance", "version": "1.0"},
    },
}


class CheckError(Exception):
    """A check inside a step failed; the message is printed as the FAIL reason."""


def check(condition: Any, message: str) -> None:
    if not condition:
        raise CheckError(message)


# --- инфраструктура ---------------------------------------------------


def ensure_port_free(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise CheckError(f"порт {port} занят: {exc}") from exc


def wait_http(url: str, *, timeout: float = 45.0, headers: dict[str, str] | None = None) -> httpx.Response:
    deadline = time.monotonic() + timeout
    last = "нет ответа"
    while time.monotonic() < deadline:
        try:
            response = httpx.get(url, headers=headers, timeout=3.0)
            if response.status_code < 500:
                return response
            last = f"HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        time.sleep(0.2)
    raise CheckError(f"{url} не ответил за {timeout:.0f}с ({last})")


def source_hashes() -> dict[str, str]:
    """Хэши исходников репозитория: данные не должны требовать изменения кода."""
    hashes: dict[str, str] = {}
    for relative in SOURCE_DIRS:
        root = REPO_ROOT / relative
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix not in SOURCE_SUFFIXES:
                continue
            hashes[path.relative_to(REPO_ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def repo_dist_snapshot() -> dict[str, str]:
    """Хэши артефакта ``<repo>/dist``: приёмка не должна его перезаписывать."""
    if not DIST_DIR.is_dir():
        return {}
    return {
        path.relative_to(REPO_ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(DIST_DIR.rglob("*"))
        if path.is_file()
    }


def changed_sources(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return [
        path
        for path in sorted(set(before) | set(after))
        if before.get(path) != after.get(path)
    ]


class Process:
    """Фоновый процесс сервера с логом в файле."""

    def __init__(self, name: str, args: list[str], env: dict[str, str], cwd: Path, log_path: Path):
        self.name = name
        self.args = args
        self.env = env
        self.cwd = cwd
        self.log_path = log_path
        self.proc: subprocess.Popen[bytes] | None = None
        self._log: Any = None

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = self.log_path.open("wb")
        self.proc = subprocess.Popen(
            self.args,
            cwd=str(self.cwd),
            env=self.env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        if self._log is not None:
            self._log.close()
            self._log = None

    def tail(self, lines: int = 25) -> str:
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "<лог недоступен>"
        return "\n".join(text.splitlines()[-lines:])


@dataclass
class Context:
    workdir: Path
    home: Path
    modules_dir: Path
    env: dict[str, str]
    processes: list[Process] = field(default_factory=list)
    source_hashes: dict[str, str] = field(default_factory=dict)
    dist_snapshot: dict[str, str] = field(default_factory=dict)
    jwt: str | None = None
    mcp_ready: bool = False
    deals_slug: str | None = None
    tasks_slug: str | None = None
    user_jwt: str | None = None
    installed_path: Path | None = None

    def start_process(self, name: str, args: list[str], cwd: Path) -> Process:
        process = Process(name, args, self.env, cwd, self.workdir / f"{name}.log")
        process.start()
        self.processes.append(process)
        return process

    def logs(self) -> str:
        parts = [f"--- {process.name}.log ---\n{process.tail()}" for process in self.processes]
        return "\n".join(parts)


def build_env(workdir: Path, home: Path, modules_dir: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith(("CRM_", "DATABASE_URL"))}
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{(workdir / 'core.db').as_posix()}",
            "CRM_SECRET_KEY": "e2e-secret-key-0123456789-abcdef",
            "CRM_SUPERADMIN_EMAIL": SUPERADMIN_EMAIL,
            "CRM_SUPERADMIN_PASSWORD": SUPERADMIN_PASSWORD,
            "CRM_MCP_API_KEY": AGENT_KEY,
            "CRM_AUTO_MODE": "false",
            "CRM_FIELD_MODULES_DIR": str(modules_dir),
            "CRM_TOKEN_TTL_SECONDS": "3600",
            "CRM_CORE_URL": CORE_URL,
            "CRM_MCP_HOST": "127.0.0.1",
            "CRM_MCP_PORT": str(MCP_PORT),
            "CRM_SKILL_DIST_DIR": str(workdir / "dist-skill"),
            "HOME": str(home),
            "PYTHONUNBUFFERED": "1",
        },
    )
    return env


def run_cli(args: list[str], *, env: dict[str, str], cwd: Path, timeout: float = 180.0):
    return subprocess.run(args, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)


def output_tail(completed: subprocess.CompletedProcess[str], lines: int = 8) -> str:
    text = f"{completed.stdout}\n{completed.stderr}".strip()
    return "\n".join(text.splitlines()[-lines:])


def login(email: str, password: str) -> str:
    response = httpx.post(
        f"{CORE_URL}/api/auth/login",
        json={"email": email, "password": password},
        timeout=15.0,
    )
    check(response.status_code == 200, f"логин {email} → HTTP {response.status_code}: {response.text[:200]}")
    token = response.json().get("access_token")
    check(isinstance(token, str) and token, "в ответе логина нет access_token")
    return token


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class Agent:
    """MCP-клиент SDK поверх streamable HTTP с ключом агента."""

    def __init__(self, url: str | None = None, key: str = AGENT_KEY) -> None:
        self.url = url or MCP_URL
        self.key = key
        self._stack: contextlib.AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> Agent:
        self._stack = contextlib.AsyncExitStack()
        streams = await self._stack.enter_async_context(
            streamablehttp_client(self.url, headers={"X-CRM-Agent-Key": self.key}),
        )
        read, write, _session_id = streams
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        assert self._stack is not None
        await self._stack.aclose()

    @property
    def session(self) -> ClientSession:
        assert self._session is not None
        return self._session

    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self.session.call_tool(tool, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        if result.isError:
            raise CheckError(f"{tool} вернул ошибку: {text}")
        return json.loads(text) if text else {}

    async def call_error(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self.session.call_tool(tool, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        check(result.isError, f"{tool} должен был вернуть ошибку, а вернул: {text}")
        start = text.find("{")
        check(start != -1, f"{tool}: в ошибке нет JSON: {text}")
        return json.loads(text[start:])

    async def tool_names(self) -> list[str]:
        result = await self.session.list_tools()
        return [tool.name for tool in result.tools]


# --- шаги --------------------------------------------------------------


def step_1(ctx: Context) -> None:
    """(8.1) crm init, логин супер-админа из ENV, MCP не стартует без ключа и стартует с ключом."""
    completed = run_cli([sys.executable, "-m", "crm_core.cli", "init"], env=ctx.env, cwd=BACKEND_DIR)
    check(
        completed.returncode == 0,
        f"crm init завершился с кодом {completed.returncode}: {output_tail(completed)}",
    )

    ctx.start_process(
        "core",
        [
            sys.executable,
            "-m",
            "uvicorn",
            "crm_core.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(CORE_PORT),
        ],
        BACKEND_DIR,
    )
    status = wait_http(f"{CORE_URL}/api/meta")
    check(status.status_code == 200, f"/api/meta вернул HTTP {status.status_code}")
    ctx.jwt = login(SUPERADMIN_EMAIL, SUPERADMIN_PASSWORD)

    no_key_env = {**ctx.env, "CRM_MCP_API_KEY": ""}
    without_key = run_cli([sys.executable, "-m", "crm_mcp", "serve"], env=no_key_env, cwd=MCP_DIR, timeout=90)
    check(without_key.returncode != 0, "MCP-сервер без CRM_MCP_API_KEY не должен стартовать")
    check(
        "CRM_MCP_API_KEY" in f"{without_key.stdout}\n{without_key.stderr}",
        "сообщение об отсутствии ключа не содержит имя переменной",
    )

    ctx.start_process("mcp", [sys.executable, "-m", "crm_mcp", "serve"], MCP_DIR)
    health = wait_http(MCP_HEALTH_URL)
    check(health.status_code == 200, f"/health вернул HTTP {health.status_code}: {health.text[:200]}")
    payload = health.json()
    check(payload.get("status") == "ok", f"/health status={payload.get('status')!r}")
    check(payload.get("core", {}).get("reachable") is True, "ядро недоступно для MCP-сервера")
    autobuilt = ctx.workdir / "dist-skill" / "crm-agent" / "manifest.json"
    check(
        autobuilt.is_file(),
        f"автосборка skill-пакета не попала в CRM_SKILL_DIST_DIR: {autobuilt}",
    )
    ctx.mcp_ready = True


def step_2(ctx: Context) -> None:
    """(8.6) /mcp без ключа и с неверным ключом → 401."""
    check(ctx.mcp_ready, "MCP-сервер не запущен (шаг 1 не выполнен)")
    headers = {"Accept": "application/json, text/event-stream"}
    for label, extra in (
        ("без ключа", {}),
        ("с неверным ключом", {"X-CRM-Agent-Key": "wrong-key"}),
    ):
        response = httpx.post(MCP_URL, json=INITIALIZE_REQUEST, headers={**headers, **extra}, timeout=15.0)
        check(response.status_code == 401, f"{label}: ожидался 401, получен {response.status_code}")
        body = response.json()
        check(body.get("error", {}).get("code") == "UNAUTHORIZED", f"{label}: код ошибки {body!r}")
        check("wrong-key" not in response.text, f"{label}: ключ клиента попал в ответ")


async def _create_deals_section(ctx: Context) -> None:
    async with Agent() as agent:
        generated = await agent.call("generate_schema_from_text", {"prompt": SCHEMA_PROMPT})
        draft = generated["draft"]
        check(draft["status"] == "pending", f"черновик не pending: {draft['status']}")
        check(
            generated["preview"]["classification"] == "additive",
            f"классификация превью: {generated['preview']['classification']}",
        )
        applied = await agent.call("apply_draft", {"draft_id": draft["id"]})
        check(applied.get("applied") is True, "apply_draft не применил черновик")
        slug = draft["operations"][0]["slug"]
        ctx.deals_slug = slug

        navigation = await agent.call("get_navigation")
        sections = {section["slug"]: section for section in navigation["sections"]}
        check(slug in sections, f"раздел {slug} не попал в навигацию: {sorted(sections)}")
        check(
            sections[slug]["name"] == "Сделки",
            f"раздел назван {sections[slug]['name']!r}, ожидалось 'Сделки' (промпт: {SCHEMA_PROMPT!r})",
        )

        record = await agent.call(
            "create_record",
            {
                "slug": slug,
                "data": {
                    "title": "Сделка E2E",
                    "amount": 150000,
                    "status": "new",
                    "phone": "+79990001122",
                },
            },
        )
        check(record.get("data", {}).get("title") == "Сделка E2E", f"запись создана некорректно: {record}")

        listed = await agent.call("list_records", {"slug": slug, "filters": ["amount:gte:100000"]})
        check(listed.get("total") == 1, f"фильтр вернул total={listed.get('total')}")
        check(listed["items"][0]["data"]["phone"] == "+79990001122", "телефон не нормализован")


def step_3(ctx: Context) -> None:
    """(8.2, 8.5) Сценарий агента через MCP + раздел в /api/navigation под JWT; код не менялся."""
    check(ctx.mcp_ready and ctx.jwt is not None, "шаг 1 не выполнен: нет ядра, JWT или MCP")
    asyncio.run(_create_deals_section(ctx))
    assert ctx.deals_slug is not None

    response = httpx.get(f"{CORE_URL}/api/navigation", headers=auth_headers(ctx.jwt or ""), timeout=15.0)
    check(response.status_code == 200, f"/api/navigation → HTTP {response.status_code}")
    slugs = [section["slug"] for section in response.json()["sections"]]
    check(ctx.deals_slug in slugs, f"раздел {ctx.deals_slug} нет в /api/navigation: {slugs}")

    changed = changed_sources(ctx.source_hashes, source_hashes())
    check(
        not changed,
        "исходники репозитория изменились (сценарий не должен требовать правок кода): "
        + ", ".join(changed),
    )


async def _add_email_test_module(ctx: Context) -> None:
    async with Agent() as agent:
        rescanned = await agent.call("rescan_modules", {"confirm": True})
        check(rescanned, "rescan_modules не вернул результат")
        trusted = await agent.call(
            "trust_module",
            {"name": NEW_MODULE, "confirm": True},
        )
        check(
            trusted.get("status") == "active",
            f"модуль {NEW_MODULE} не активирован после trust_module: {trusted}",
        )
        modules = await agent.call("list_modules")
        names = {module["name"] for module in modules["modules"]}
        check(NEW_MODULE in names, f"модуль {NEW_MODULE} нет в list_modules: {sorted(names)}")

        field = await agent.call(
            "add_field",
            {
                "slug": ctx.deals_slug or "",
                "key": "contact_email",
                "label": "Email клиента",
                "type": NEW_MODULE,
            },
        )
        check(field["preview"]["classification"] == "additive", "поле нового модуля должно быть аддитивным")
        applied = await agent.call("apply_draft", {"draft_id": field["draft"]["id"]})
        check(applied.get("applied") is True, "черновик с новым полем не применён")

        schema = await agent.call("get_collection_schema", {"slug": ctx.deals_slug or ""})
        fields = {item["key"]: item for item in schema["fields"]}
        check(fields.get("contact_email", {}).get("type") == NEW_MODULE, "поле contact_email не создано")

        record = await agent.call(
            "create_record",
            {
                "slug": ctx.deals_slug or "",
                "data": {"title": "Клиент с email", "contact_email": "client@example.com"},
            },
        )
        check(
            record.get("data", {}).get("contact_email") == "client@example.com",
            f"значение нового поля не сохранилось: {record}",
        )


def prepare_new_field_module(ctx: Context) -> None:
    source = FIELD_MODULES_DIR / "text"
    target = ctx.modules_dir / NEW_MODULE
    target.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(
        {
            "name": NEW_MODULE,
            "title": "Email (тестовый модуль)",
            "description": "Копия text для приёмочного сценария",
            "input_component": "EmailTestField",
        },
    )
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for extra in sorted(source.glob("*.py")):
        shutil.copy2(extra, target / extra.name)


def step_4(ctx: Context) -> None:
    """(8.3) Новый модуль поля в tmp field_modules: rescan, add_field, запись с новым полем."""
    check(ctx.deals_slug is not None, "шаг 3 не создал раздел")
    prepare_new_field_module(ctx)
    asyncio.run(_add_email_test_module(ctx))


async def _grant_and_create_second_section(ctx: Context) -> None:
    async with Agent() as agent:
        user = await agent.call(
            "create_user",
            {
                "email": USER_EMAIL,
                "password": USER_PASSWORD,
                "display_name": "E2E пользователь",
            },
        )
        check(user.get("email") == USER_EMAIL, f"пользователь не создан: {user}")
        granted = await agent.call(
            "grant_access",
            {"collection": ctx.deals_slug or "", "email": USER_EMAIL, "can_read": True, "can_write": False},
        )
        check(granted.get("email") == USER_EMAIL, "grant_access вернул неожиданный ответ")

        second = await agent.call(
            "create_draft",
            {
                "operations": [
                    {
                        "op": "create_collection",
                        "slug": "tasks",
                        "name": "Задачи",
                        "fields": [{"key": "title", "label": "Название", "type": "text", "required": True}],
                    },
                ],
            },
        )
        applied = await agent.call("apply_draft", {"draft_id": second["draft"]["id"]})
        check(applied.get("applied") is True, "вторая коллекция не создана")
        ctx.tasks_slug = "tasks"


def step_5(ctx: Context) -> None:
    """(8.4) Пользователь видит только выданный раздел; чужой раздел → 403 FORBIDDEN."""
    check(ctx.deals_slug is not None, "шаг 3 не создал раздел")
    asyncio.run(_grant_and_create_second_section(ctx))
    ctx.user_jwt = login(USER_EMAIL, USER_PASSWORD)

    navigation = httpx.get(f"{CORE_URL}/api/navigation", headers=auth_headers(ctx.user_jwt), timeout=15.0)
    check(navigation.status_code == 200, f"/api/navigation пользователя → HTTP {navigation.status_code}")
    slugs = [section["slug"] for section in navigation.json()["sections"]]
    check(slugs == [ctx.deals_slug], f"пользователь должен видеть только {ctx.deals_slug}, а видит {slugs}")

    forbidden = httpx.get(
        f"{CORE_URL}/api/collections/{ctx.tasks_slug}",
        headers=auth_headers(ctx.user_jwt),
        timeout=15.0,
    )
    check(forbidden.status_code == 403, f"доступ к чужому разделу: HTTP {forbidden.status_code}")
    check(
        forbidden.json().get("error", {}).get("code") == "FORBIDDEN",
        f"код ошибки доступа: {forbidden.text[:200]}",
    )


async def _check_audit(ctx: Context) -> None:
    async with Agent() as agent:
        applied = await agent.call(
            "get_audit_log",
            {"actor_type": "agent", "operation": "draft.apply", "limit": 50},
        )
        check(applied.get("total", 0) >= 1, "в аудите нет применений черновика агентом")
        check(
            all(item["actor_type"] == "agent" for item in applied["items"]),
            "в аудите есть записи не от агента",
        )
        check(
            any(item["target"].startswith("draft:") for item in applied["items"]),
            "в аудите применений нет цели draft:<id>",
        )

        records = await agent.call(
            "get_audit_log",
            {"actor_type": "agent", "operation": "record.create", "limit": 50},
        )
        check(records.get("total", 0) >= 1, "в аудите нет создания записей агентом")


def step_6(ctx: Context) -> None:
    """(8.7) Аудит содержит действия агента: применение черновика и создание записи."""
    check(ctx.deals_slug is not None, "шаг 3 не создал данные для аудита")
    asyncio.run(_check_audit(ctx))


def skill_install(ctx: Context) -> Path:
    completed = run_cli(
        [sys.executable, "-m", "crm_mcp", "skill", "install", "--agent", "claude-code"],
        env=ctx.env,
        cwd=MCP_DIR,
    )
    check(completed.returncode == 0, f"skill install: код {completed.returncode}: {output_tail(completed)}")
    installed = ctx.home / ".claude" / "skills" / "crm-agent"
    check((installed / "manifest.json").is_file(), f"пакет не установлен в {installed}")
    return installed


def skill_check(path: Path, ctx: Context) -> subprocess.CompletedProcess[str]:
    return run_cli(
        [sys.executable, "-m", "crm_mcp", "skill", "check", "--path", str(path)],
        env=ctx.env,
        cwd=MCP_DIR,
    )


def step_7(ctx: Context) -> None:
    """(8.8) install в tmp HOME, check exit 0, tools манифеста = tools/list, версии совместимы."""
    check(ctx.mcp_ready, "MCP-сервер не запущен (шаг 1 не выполнен)")
    ctx.installed_path = skill_install(ctx)
    installed = ctx.installed_path

    checked = skill_check(installed, ctx)
    check(
        checked.returncode == 0,
        f"skill check установленного пакета: код {checked.returncode}: {output_tail(checked)}",
    )
    check(json.loads(checked.stdout).get("compatible") is True, "skill check вернул compatible=false")

    manifest = json.loads((installed / "manifest.json").read_text(encoding="utf-8"))
    check(manifest["mcp"]["url"] == MCP_URL, f"URL в манифесте: {manifest['mcp']['url']}")
    check(AGENT_KEY not in (installed / "manifest.json").read_text(encoding="utf-8"), "ключ попал в манифест")

    async def _verify_tools() -> dict[str, Any]:
        async with Agent() as agent:
            names = set(await agent.tool_names())
            missing = sorted({tool["name"] for tool in manifest["tools"]} - names)
            check(not missing, f"tools из манифеста отсутствуют на сервере: {missing}")
            return await agent.call(
                "check_skill_compatibility",
                {
                    "skill_version": manifest["skill_version"],
                    "core_version": manifest["core_version"],
                },
            )

    verdict = asyncio.run(_verify_tools())
    check(verdict.get("compatible") is True, f"check_skill_compatibility: {verdict}")

    changed = changed_sources(ctx.dist_snapshot, repo_dist_snapshot())
    check(not changed, "приёмка изменила артефакт <repo>/dist: " + ", ".join(changed))


def step_8(ctx: Context) -> None:
    """(8.9) Несовместимая версия пакета → skill check exit 3 и SKILL_VERSION_MISMATCH."""
    check(ctx.installed_path is not None, "шаг 7 не установил пакет")
    bad = ctx.workdir / "bad-skill"
    shutil.copytree(ctx.installed_path, bad)
    manifest_path = bad / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["skill_version"] = "0.2.0"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    checked = skill_check(bad, ctx)
    check(checked.returncode == 3, f"ожидался exit 3, получен {checked.returncode}: {output_tail(checked)}")
    payload = json.loads(checked.stdout)
    check(
        payload.get("error", {}).get("code") == "SKILL_VERSION_MISMATCH",
        f"код ошибки: {payload.get('error', {}).get('code')}",
    )
    check(
        set(payload["error"]["details"]) == {"skill", "server", "core"},
        f"details ошибки: {payload['error']['details']}",
    )


def _load_scenario_module() -> Any:
    tests_dir = str(REPO_ROOT / "mcp_server" / "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    return importlib.import_module("autoservice_scenario")


@contextlib.asynccontextmanager
async def _open_scoped_agent(ctx: Context, key: str) -> AsyncIterator[Agent]:
    port = NARROW_MCP_PORT
    env = {
        **ctx.env,
        "CRM_MCP_API_KEY": key,
        "CRM_MCP_PORT": str(port),
        "CRM_SKILL_AUTOBUILD": "0",
    }
    process = Process(
        "mcp-narrow",
        [sys.executable, "-m", "crm_mcp", "serve"],
        env,
        MCP_DIR,
        ctx.workdir / "mcp-narrow.log",
    )
    process.start()
    try:
        health = wait_http(f"http://127.0.0.1:{port}/health")
        check(
            health.status_code == 200,
            f"MCP с узким ключом: /health HTTP {health.status_code}: {health.text[:200]}",
        )
        async with Agent(url=f"http://127.0.0.1:{port}/mcp", key=key) as agent:
            yield agent
    finally:
        process.stop()


async def _run_autoservice(ctx: Context, scenario: Any) -> dict[str, Any]:
    async with Agent() as agent:
        async def create_scoped_key(name: str, scopes: list[str]) -> str:
            response = httpx.post(
                f"{CORE_URL}/api/keys",
                json={"name": name, "scopes": scopes},
                headers=auth_headers(ctx.jwt or ""),
                timeout=15.0,
            )
            check(
                response.status_code == 201,
                f"выпуск ключа {name}: HTTP {response.status_code}: {response.text[:200]}",
            )
            key = response.json().get("key")
            check(isinstance(key, str) and key, f"в ответе /api/keys нет ключа: {response.text[:200]}")
            return key

        def open_scoped_client(key: str) -> Any:
            return _open_scoped_agent(ctx, key)

        return await scenario.run_autoservice_scenario(
            agent,
            create_scoped_key=create_scoped_key,
            open_scoped_client=open_scoped_client,
        )


def step_9(ctx: Context) -> None:
    check(ctx.mcp_ready and ctx.jwt is not None, "шаг 1 не выполнен: нет ядра, JWT или MCP")
    scenario = _load_scenario_module()
    try:
        summary = asyncio.run(_run_autoservice(ctx, scenario))
    except scenario.ScenarioError as exc:
        raise CheckError(str(exc)) from exc
    check(
        summary.get("funnel_total") == {"count": 3, "amount_minor": 6000000},
        f"итог воронки «Ремонт»: {summary.get('funnel_total')}",
    )


STEPS: tuple[tuple[str, str, Any], ...] = (
    ("1", "8.1 crm init, логин супер-админа, старт MCP без ключа и с ключом", step_1),
    ("2", "8.6 /mcp без ключа и с неверным ключом → 401", step_2),
    ("3", "8.2/8.5 сценарий агента через MCP, раздел в навигации, данные без правок кода", step_3),
    ("4", "8.3 новый модуль поля: rescan, add_field, запись", step_4),
    ("5", "8.4 права: пользователь видит только выданный раздел, чужой → 403", step_5),
    ("6", "8.7 аудит действий агента", step_6),
    ("7", "8.8 install skill-пакета, check, tools и совместимость", step_7),
    ("8", "8.9 несовместимая версия пакета → exit 3", step_8),
)

AUTOSERVICE_STEP: tuple[str, str, Any] = (
    "9",
    "8.5 сценарий «CRM для автосервиса» через MCP",
    step_9,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E2E-приёмка ЦРМ (OpenSpec 8.1–8.9)")
    parser.add_argument(
        "--scenario",
        choices=("all", "acceptance", "autoservice"),
        default="all",
        help="all — шаги 1–8 и сценарий автосервиса, acceptance — шаги 1–8, autoservice — шаг 1 и сценарий",
    )
    parser.add_argument("--core-port", type=int, default=CORE_PORT, help="порт ядра")
    parser.add_argument("--mcp-port", type=int, default=MCP_PORT, help="порт MCP-сервера")
    parser.add_argument("--narrow-port", type=int, default=NARROW_MCP_PORT, help="порт MCP с узким ключом")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global CORE_PORT, MCP_PORT, NARROW_MCP_PORT, CORE_URL, MCP_URL, MCP_HEALTH_URL
    args = parse_args(argv)
    CORE_PORT = args.core_port
    MCP_PORT = args.mcp_port
    NARROW_MCP_PORT = args.narrow_port
    CORE_URL = f"http://127.0.0.1:{CORE_PORT}"
    MCP_URL = f"http://127.0.0.1:{MCP_PORT}/mcp"
    MCP_HEALTH_URL = f"http://127.0.0.1:{MCP_PORT}/health"
    if args.scenario == "autoservice":
        selected: tuple[tuple[str, str, Any], ...] = (STEPS[0], AUTOSERVICE_STEP)
    elif args.scenario == "acceptance":
        selected = STEPS
    else:
        selected = (*STEPS, AUTOSERVICE_STEP)
    workdir = Path(tempfile.mkdtemp(prefix="crm-e2e-"))
    home = workdir / "home"
    home.mkdir()
    modules_dir = workdir / "field_modules"
    shutil.copytree(FIELD_MODULES_DIR, modules_dir, ignore=shutil.ignore_patterns("__pycache__"))
    env = build_env(workdir, home, modules_dir)
    ctx = Context(
        workdir=workdir,
        home=home,
        modules_dir=modules_dir,
        env=env,
        source_hashes=source_hashes(),
        dist_snapshot=repo_dist_snapshot(),
    )

    print("E2E-приёмка ЦРМ (OpenSpec 8.1–8.9)")
    print(f"  рабочая копия: {workdir}")
    print(f"  ядро: {CORE_URL} · MCP: {MCP_URL} · HOME={home}")
    print()

    results: list[bool] = []
    try:
        ports = [CORE_PORT, MCP_PORT]
        if args.scenario != "acceptance":
            ports.append(NARROW_MCP_PORT)
        for port in ports:
            ensure_port_free(port)

        for number, title, step in selected:
            try:
                step(ctx)
            except CheckError as exc:
                results.append(False)
                print(f"FAIL шаг {number} ({title}): {exc}")
                print(ctx.logs())
            except Exception as exc:  # noqa: BLE001 - любой сбой шага = FAIL с причиной
                results.append(False)
                print(f"FAIL шаг {number} ({title}): {type(exc).__name__}: {exc}")
                traceback.print_exc()
                print(ctx.logs())
            else:
                results.append(True)
                print(f"PASS шаг {number} ({title})")
                if number == "1":
                    print(f"  ядро: {CORE_URL} · MCP: {MCP_URL}")
    finally:
        for process in reversed(ctx.processes):
            process.stop()

    passed = sum(results)
    print()
    print(f"Итог: {passed}/{len(selected)} шагов PASS")
    if passed == len(selected):
        shutil.rmtree(workdir, ignore_errors=True)
        return 0
    print(f"Временные файлы сохранены для разбора: {workdir}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
