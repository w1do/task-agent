from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, make_settings
from sqlalchemy import inspect

from crm_core.app_modules import build_builtin_registry
from crm_core.config import Settings
from crm_core.modules_registry import BUILTIN_MODULE_NAMES
from crm_domain import models as domain_models
from crm_domain.contacts.models import Company, Contact
from crm_domain.deals.models import Deal, DealStageHistory
from crm_domain.pipelines.models import Pipeline, Stage
from crm_domain.task_queue.models import Job
from crm_domain.tasks.models import Reminder, Task
from crm_domain.timeline.models import Activity, Comment, Mention, Notification

DOMAIN_MODULES = (
    "crm_contacts",
    "crm_pipelines",
    "crm_deals",
    "crm_tasks",
    "crm_timeline",
    "task_queue",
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


def test_builtin_registry_contains_domain_modules_with_contract() -> None:
    registry = build_builtin_registry()
    for name in DOMAIN_MODULES:
        assert name in BUILTIN_MODULE_NAMES
        spec = registry.get(name)
        assert spec.routers
        assert spec.mcp_tool_specs
        assert spec.migrations
        assert spec.scopes
        for tool in spec.mcp_tool_specs:
            assert tool.name and tool.scope and tool.description
        for migration in spec.migrations:
            assert migration.path.endswith(".py")
    order = [module.name for module in registry.topological_order()]
    for module in registry.all():
        for dependency in module.dependencies:
            assert order.index(dependency) < order.index(module.name)
    tasks = registry.get("crm_tasks")
    assert any(handler.kind == "crm.task.reminder" for handler in tasks.job_handlers)
    queue = registry.get("task_queue")
    assert queue.background_tasks
    assert any("crm:contacts:read" == scope for scope in registry.get("crm_contacts").scopes)
    assert "crm:deals:write" in registry.get("crm_deals").scopes


def test_domain_models_are_tenant_scoped() -> None:
    domain_models.register()
    for model in (
        Contact,
        Company,
        Deal,
        DealStageHistory,
        Pipeline,
        Stage,
        Task,
        Reminder,
        Activity,
        Comment,
        Mention,
        Notification,
        Job,
    ):
        columns = {column.name for column in inspect(model).columns}
        assert "tenant_id" in columns, model.__name__


def test_disabled_domain_modules_hide_routes_and_keep_core(tmp_path) -> None:
    base = [
        name
        for name in BUILTIN_MODULE_NAMES
        if name not in {"crm_contacts", "crm_pipelines", "crm_deals", "crm_tasks", "crm_timeline"}
    ]
    settings = make_settings(
        tmp_path,
        name="domain-off.db",
        enabled_modules=base,
        task_queue_worker_enabled=False,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        headers = {"X-CRM-Agent-Key": AGENT_KEY}
        assert client.get("/api/crm/contacts", headers=headers).status_code == 404
        assert client.get("/api/crm/deals", headers=headers).status_code == 404
        assert client.get("/api/crm/pipelines", headers=headers).status_code == 404
        assert client.get("/api/crm/tasks", headers=headers).status_code == 404
        assert client.get("/api/crm/notifications", headers=headers).status_code == 404
        assert client.get("/api/jobs", headers=headers).status_code == 200
        assert client.get("/health").status_code == 200
        meta = client.get("/api/meta").json()
        assert "crm_contacts" not in meta["enabled_modules"]
        assert "task_queue" in meta["enabled_modules"]


def test_enabled_domain_modules_expose_routes_tools_and_meta(tmp_path) -> None:
    settings = make_settings(tmp_path, name="domain-on.db", task_queue_worker_enabled=False)
    app = build_app(settings)
    with TestClient(app) as client:
        headers = {"X-CRM-Agent-Key": AGENT_KEY}
        assert client.get("/api/crm/contacts", headers=headers).status_code == 200
        assert client.get("/api/crm/companies", headers=headers).status_code == 200
        assert client.get("/api/crm/deals", headers=headers).status_code == 200
        assert client.get("/api/crm/pipelines", headers=headers).status_code == 200
        assert client.get("/api/crm/tasks", headers=headers).status_code == 200
        assert client.get("/api/jobs", headers=headers).status_code == 200
        meta = client.get("/api/meta").json()
        modules = {item["name"]: item for item in meta["modules"]}
        for name in DOMAIN_MODULES:
            assert name in meta["enabled_modules"]
            assert modules[name]["routes"]
            assert modules[name]["mcp_tool_specs"]
            assert modules[name]["migrations"]
        contacts_tools = {tool["name"] for tool in modules["crm_contacts"]["mcp_tool_specs"]}
        assert {"list_contacts", "create_contact", "delete_contact"} <= contacts_tools
        tasks = modules["crm_tasks"]
        assert tasks["job_handlers"] == ["crm.task.reminder"]
        jobs = modules["task_queue"]
        assert jobs["background_tasks"] == ["_queue_worker_task"]
        pipelines = client.get("/api/crm/pipelines", headers=headers).json()
        assert pipelines["total"] >= 1
        assert pipelines["items"][0]["is_default"] is True


def test_single_disabled_domain_module_hides_only_its_routes(tmp_path) -> None:
    enabled = [name for name in BUILTIN_MODULE_NAMES if name != "crm_contacts"]
    settings = make_settings(
        tmp_path,
        name="contacts-off.db",
        enabled_modules=enabled,
        task_queue_worker_enabled=False,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        headers = {"X-CRM-Agent-Key": AGENT_KEY}
        assert client.get("/api/crm/contacts", headers=headers).status_code == 404
        assert client.get("/api/crm/companies", headers=headers).status_code == 404
        assert client.get("/api/crm/deals", headers=headers).status_code == 200
        assert client.get("/api/crm/pipelines", headers=headers).status_code == 200
        meta = client.get("/api/meta").json()
        assert "crm_contacts" not in meta["enabled_modules"]
        assert "crm_deals" in meta["enabled_modules"]


def test_settings_enabled_modules_include_domain_by_default() -> None:
    settings = _settings_without_env()
    assert settings.enabled_modules == list(BUILTIN_MODULE_NAMES)
    for name in DOMAIN_MODULES:
        assert name in settings.enabled_modules
