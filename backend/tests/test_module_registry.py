from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Awaitable
from typing import Any

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from helpers import FIELD_MODULES_DIR, build_app, make_settings

from crm_core.app_modules import build_builtin_registry
from crm_core.cli import main as cli_main
from crm_core.config import Settings, get_settings
from crm_core.context import AppContext
from crm_core.modules_registry import (
    BUILTIN_MODULE_NAMES,
    McpToolSpec,
    ModuleRegistry,
    ModuleRegistryError,
    ModuleSpec,
)


def _settings_without_env(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "secret_key": "test-secret-key-0123456789",
        "superadmin_email": "admin@example.com",
        "superadmin_password": "superadmin-pass",
        "mcp_api_key": "test-agent-key-0123456789",
    }
    values.update(overrides)
    return Settings(**values)


def _reports_registry(
    started: threading.Event,
    stopped: threading.Event,
) -> ModuleRegistry:
    registry = build_builtin_registry()
    router = APIRouter()

    @router.get("/api/reports/ping")
    def reports_ping() -> dict[str, str]:
        return {"module": "reports"}

    async def reports_background() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    def reports_factory(_ctx: AppContext) -> Awaitable[None] | None:
        return reports_background()

    registry.register(
        ModuleSpec(
            name="reports",
            title="Отчёты",
            routers=(router,),
            mcp_tool_specs=(
                McpToolSpec(
                    name="reports_ping",
                    scope="records:read:*",
                    description="Проверка отчётов",
                ),
            ),
            background_tasks=(reports_factory,),
            permissions=("reports.read",),
            scopes=("records:read:*",),
            locales=("ru", "en"),
            dependencies=("records",),
        ),
    )
    return registry


def test_settings_enabled_modules_defaults_to_all_builtins() -> None:
    settings = _settings_without_env()
    assert settings.enabled_modules == list(BUILTIN_MODULE_NAMES)


def test_settings_enabled_modules_parses_env(monkeypatch) -> None:
    monkeypatch.setenv("CRM_ENABLED_MODULES", "core, records")
    settings = _settings_without_env()
    assert settings.enabled_modules == ["core", "records"]


def test_builtin_registry_matches_declared_names_and_capabilities() -> None:
    registry = build_builtin_registry()
    assert registry.names() == BUILTIN_MODULE_NAMES
    order = [module.name for module in registry.topological_order()]
    for module in registry.all():
        for dependency in module.dependencies:
            assert order.index(dependency) < order.index(module.name)
    records = registry.get("records")
    assert any(tool.name == "list_records" for tool in records.mcp_tool_specs)
    assert "records:read:*" in records.scopes
    assert "ru" in records.locales
    assert records.routers
    assert records.migrations


def test_registry_resolves_dependency_closure() -> None:
    registry = build_builtin_registry()
    resolved = [module.name for module in registry.resolve(["records"])]
    assert resolved == ["core", "auth", "schema", "records"]
    with pytest.raises(ModuleRegistryError):
        registry.resolve(["missing"])


def test_registry_rejects_cycles_duplicates_and_unknown_dependencies() -> None:
    cyclic = ModuleRegistry(
        (
            ModuleSpec(name="a", title="A", dependencies=("b",)),
            ModuleSpec(name="b", title="B", dependencies=("a",)),
        ),
    )
    with pytest.raises(ModuleRegistryError):
        cyclic.topological_order()

    unknown = ModuleRegistry(
        (ModuleSpec(name="a", title="A", dependencies=("missing",)),),
    )
    with pytest.raises(ModuleRegistryError):
        unknown.topological_order()

    duplicate = ModuleRegistry((ModuleSpec(name="a", title="A"),))
    with pytest.raises(ModuleRegistryError):
        duplicate.register(ModuleSpec(name="a", title="B"))


def test_meta_lists_enabled_modules_and_capabilities(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert meta["core_version"] == "0.1.0"
    assert meta["api_version"] == "1"
    assert meta["status"] == "ok"
    assert meta["enabled_modules"] == list(BUILTIN_MODULE_NAMES)
    modules = {item["name"]: item for item in meta["modules"]}
    assert set(modules) == set(BUILTIN_MODULE_NAMES)
    records = modules["records"]
    assert records["mcp_tool_specs"][0]["name"] == "list_records"
    assert all(
        tool["scope"] and tool["description"]
        for tool in records["mcp_tool_specs"]
    )
    assert any(
        route["path"] == "/api/collections/{slug}/records"
        for route in records["routes"]
    )
    assert modules["backups"]["background_tasks"] == ["_backup_scheduler_task"]
    assert modules["migrations"]["background_tasks"] == ["_migration_worker_task"]


def test_disabled_module_routes_return_404(tmp_path) -> None:
    settings = make_settings(
        tmp_path,
        name="registry-disabled.db",
        enabled_modules=["core", "auth", "schema", "records", "modules"],
    )
    app = build_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/backups").status_code == 404
        assert client.get("/api/audit").status_code == 404
        assert client.get("/api/migrations").status_code == 404
        assert client.get("/api/tenants").status_code == 404
        assert client.get("/health").status_code == 200
        meta = client.get("/api/meta").json()
        assert meta["enabled_modules"] == ["core", "auth", "schema", "records", "modules"]
        assert "backups" not in meta["enabled_modules"]


def test_programmatic_module_adds_routes_tools_and_background_task(tmp_path) -> None:
    started = threading.Event()
    stopped = threading.Event()
    registry = _reports_registry(started, stopped)
    settings = make_settings(
        tmp_path,
        name="registry-custom.db",
        enabled_modules=[*BUILTIN_MODULE_NAMES, "reports"],
    )
    app = build_app(settings, module_registry=registry)
    with TestClient(app) as client:
        assert started.wait(timeout=5)
        response = client.get("/api/reports/ping")
        assert response.status_code == 200
        assert response.json() == {"module": "reports"}
        meta = client.get("/api/meta").json()
        assert meta["enabled_modules"][-1] == "reports"
        modules = {item["name"]: item for item in meta["modules"]}
        report = modules["reports"]
        assert report["dependencies"] == ["records"]
        assert report["mcp_tool_specs"] == [
            {
                "name": "reports_ping",
                "scope": "records:read:*",
                "description": "Проверка отчётов",
            },
        ]
        assert report["permissions"] == ["reports.read"]
        assert report["scopes"] == ["records:read:*"]
        assert report["locales"] == ["ru", "en"]
        assert report["background_tasks"] == ["reports_factory"]
        assert report["routes"] == [{"path": "/api/reports/ping", "methods": ["GET"]}]
    assert stopped.wait(timeout=5)


def test_registered_module_is_absent_when_not_enabled(tmp_path) -> None:
    started = threading.Event()
    stopped = threading.Event()
    registry = _reports_registry(started, stopped)
    settings = make_settings(tmp_path, name="registry-off.db")
    app = build_app(settings, module_registry=registry)
    with TestClient(app) as client:
        assert client.get("/api/reports/ping").status_code == 404
        assert not started.is_set()
        meta = client.get("/api/meta").json()
        assert "reports" not in meta["enabled_modules"]
    assert not stopped.is_set()


def test_cli_modules_app_list(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    monkeypatch.delenv("CRM_ENABLED_MODULES", raising=False)
    get_settings.cache_clear()
    try:
        assert cli_main(["modules-app", "list"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["enabled_modules"] == list(BUILTIN_MODULE_NAMES)
        modules = {item["name"]: item for item in payload["modules"]}
        assert any(
            tool["name"] == "list_records"
            for tool in modules["records"]["mcp_tool_specs"]
        )
        assert modules["migrations"]["background_tasks"] == ["_migration_worker_task"]

        monkeypatch.setenv("CRM_ENABLED_MODULES", "core,audit")
        get_settings.cache_clear()
        assert cli_main(["modules-app", "list"]) == 0
        filtered = json.loads(capsys.readouterr().out)
        assert filtered["enabled_modules"] == ["core", "audit"]
        assert {item["name"] for item in filtered["modules"]} == {"core", "audit"}
    finally:
        get_settings.cache_clear()
