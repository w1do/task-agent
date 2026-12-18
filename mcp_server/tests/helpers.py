from __future__ import annotations

import asyncio
import contextlib
import json
import shutil
import threading
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from crm_core.config import Settings as CoreSettings
from crm_core.db import create_schema
from crm_core.main import create_app as create_core_app
from crm_core.services import modules as core_modules_service
from fastapi import FastAPI
from mcp.shared.memory import create_connected_server_and_client_session

from crm_mcp.app import CrmServer, build_server
from crm_mcp.auth import AgentKeyMiddleware
from crm_mcp.config import Settings

ROOT = Path(__file__).resolve().parents[2]
FIELD_MODULES_DIR = ROOT / "field_modules"

AGENT_KEY = "test-agent-key-0123456789"
SUPERADMIN_EMAIL = "admin@example.com"
SUPERADMIN_PASSWORD = "superadmin-pass"
MCP_BASE_URL = "http://127.0.0.1:8765"

INITIALIZE_REQUEST: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0.1.0"},
    },
}


def make_core_settings(
    tmp_path: Path,
    *,
    auto_mode: bool = False,
    name: str = "core.db",
    modules_dir: Path | None = None,
    extra: dict[str, Any] | None = None,
) -> CoreSettings:
    options: dict[str, Any] = {
        "database_url": f"sqlite:///{(tmp_path / name).as_posix()}",
        "secret_key": "test-secret-key-0123456789-abcdefghij",
        "superadmin_email": SUPERADMIN_EMAIL,
        "superadmin_password": SUPERADMIN_PASSWORD,
        "mcp_api_key": AGENT_KEY,
        "auto_mode": auto_mode,
        "field_modules_dir": modules_dir or FIELD_MODULES_DIR,
        "log_stream": "stderr",
        "backup_dir": tmp_path / "backups",
    }
    if extra:
        options.update(extra)
    return CoreSettings(
        **options,
    )


def make_mcp_settings(
    *,
    api_key: str = AGENT_KEY,
    core_url: str = MCP_BASE_URL,
    skill_dist_dir: Path | None = None,
    skill_autobuild: bool = True,
    mode: str = "http",
    disabled_modules: list[str] | None = None,
) -> Settings:
    return Settings(
        mcp_api_key=api_key,
        core_url=core_url,
        host="127.0.0.1",
        port=8765,
        skill_dist_dir=skill_dist_dir,
        skill_autobuild=skill_autobuild,
        mode=mode,
        disabled_modules=disabled_modules or [],
    )


def build_core_app(settings: CoreSettings) -> FastAPI:
    return create_core_app(settings)


def error_payload(text: str) -> dict[str, Any]:
    start = text.find("{")
    assert start != -1, text
    return json.loads(text[start:])


def error_code(text: str) -> str:
    return str(error_payload(text)["error"]["code"])


@dataclass
class Stack:
    core_app: FastAPI
    server: CrmServer
    session: Any

    async def call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self.session.call_tool(name, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        assert not result.isError, text
        return json.loads(text) if text else {}

    async def call_raw(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[bool, str]:
        result = await self.session.call_tool(name, arguments or {})
        text = "".join(block.text for block in result.content if getattr(block, "text", None))
        return bool(result.isError), text


@contextlib.asynccontextmanager
async def open_stack(
    tmp_path: Path,
    *,
    auto_mode: bool = False,
    api_key: str = AGENT_KEY,
    modules_dir: Path | None = None,
    skill_dist_dir: Path | None = None,
    mode: str = "http",
    core_extra: dict[str, Any] | None = None,
    disabled_modules: list[str] | None = None,
) -> AsyncIterator[Stack]:
    core_app = build_core_app(
        make_core_settings(
            tmp_path,
            auto_mode=auto_mode,
            modules_dir=modules_dir,
            extra=core_extra,
        ),
    )
    await create_schema(core_app.state.ctx.engine)
    async with core_app.state.ctx.session_factory() as session:
        await core_modules_service.bootstrap_module_trust(session, core_app.state.ctx.settings)
        await session.commit()
    async with core_app.router.lifespan_context(core_app):
        mcp_settings = make_mcp_settings(
            api_key=api_key,
            skill_dist_dir=skill_dist_dir,
            mode=mode,
            disabled_modules=disabled_modules,
        )
        server = build_server(
            mcp_settings,
            transport=httpx.ASGITransport(app=core_app) if mode == "http" else None,
            core_ctx=core_app.state.ctx if mode == "embedded" else None,
        )
        try:
            async with create_connected_server_and_client_session(server.mcp) as session:
                await session.initialize()
                yield Stack(core_app=core_app, server=server, session=session)
        finally:
            await server.aclose()


@contextlib.asynccontextmanager
async def open_http_client(server: CrmServer, api_key: str = AGENT_KEY) -> AsyncIterator[httpx.AsyncClient]:
    starlette_app = server.http_app()
    app = AgentKeyMiddleware(starlette_app, api_key)
    async with starlette_app.router.lifespan_context(starlette_app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=MCP_BASE_URL) as client:
            yield client


def exploding_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("core is down", request=request)

    return httpx.MockTransport(handler)


def copy_field_modules(target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    for child in FIELD_MODULES_DIR.iterdir():
        if child.is_dir():
            shutil.copytree(child, target / child.name)
    return target


def write_field_module(directory: Path, name: str, *, version: str = "1.0.0") -> Path:
    target = directory / name
    target.mkdir(parents=True, exist_ok=True)
    manifest = {
        "name": name,
        "version": version,
        "core_compat": ">=0.1.0 <1.0.0",
        "title": name.title(),
        "description": "",
        "input_component": f"{name.title()}Field",
        "config_schema": {},
        "value_schema": {},
        "migrations": [],
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return target


def prepare_cli_env(monkeypatch: Any, core_url: str, tmp_path: Path, *, mcp_port: int = 1) -> Path:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CRM_CORE_URL", core_url)
    monkeypatch.setenv("CRM_MCP_API_KEY", AGENT_KEY)
    monkeypatch.setenv("CRM_MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("CRM_MCP_PORT", str(mcp_port))
    monkeypatch.setenv("HOME", str(home))
    return home


@contextlib.contextmanager
def running_core(tmp_path: Path, *, modules_dir: Path | None = None) -> Iterator[tuple[str, CoreSettings]]:
    settings = make_core_settings(tmp_path, modules_dir=modules_dir)
    app = build_core_app(settings)
    asyncio.run(create_schema(app.state.ctx.engine))

    async def _bootstrap_trust() -> None:
        async with app.state.ctx.session_factory() as session:
            await core_modules_service.bootstrap_module_trust(session, settings)
            await session.commit()

    asyncio.run(_bootstrap_trust())
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="on"),
    )
    thread = threading.Thread(target=server.run, name="crm-core-test", daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("Ядро не запустилось за 30 секунд")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}", settings
    finally:
        server.should_exit = True
        thread.join(timeout=20)

@contextlib.contextmanager
def running_mcp(settings: Settings) -> Iterator[str]:
    server = build_server(settings)
    app = server.protected_app(settings.require_api_key())
    uvicorn_server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="on"),
    )
    thread = threading.Thread(target=uvicorn_server.run, name="crm-mcp-test", daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not uvicorn_server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("MCP-сервер не запустился за 30 секунд")
        time.sleep(0.02)
    port = uvicorn_server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        uvicorn_server.should_exit = True
        thread.join(timeout=20)
