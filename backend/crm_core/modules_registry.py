from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from fastapi.routing import APIRoute

if TYPE_CHECKING:
    from .context import AppContext

BUILTIN_MODULE_NAMES: tuple[str, ...] = (
    "core",
    "auth",
    "keys",
    "tenants",
    "schema",
    "records",
    "modules",
    "audit",
    "backups",
    "migrations",
    "crm_contacts",
    "crm_pipelines",
    "crm_deals",
    "task_queue",
    "crm_tasks",
    "crm_timeline",
    "crm_attachments",
    "crm_import_export",
    "crm_dedup",
    "crm_webhooks",
    "crm_automations",
    "crm_reports",
)

BackgroundTaskFactory = Callable[["AppContext"], Coroutine[Any, Any, None] | None]
StartupTaskFactory = Callable[["AppContext"], Coroutine[Any, Any, None]]
JobHandler = Callable[["AppContext", dict[str, Any]], Coroutine[Any, Any, None]]


class ModuleRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    scope: str
    description: str


@dataclass(frozen=True)
class MigrationSpec:
    path: str
    revisions: tuple[str, ...] = ()


@dataclass(frozen=True)
class JobHandlerSpec:
    kind: str
    handler: JobHandler


@dataclass(frozen=True)
class ModuleSpec:
    name: str
    title: str
    routers: tuple[APIRouter, ...] = ()
    mcp_tool_specs: tuple[McpToolSpec, ...] = ()
    migrations: tuple[MigrationSpec, ...] = ()
    background_tasks: tuple[BackgroundTaskFactory, ...] = ()
    startup_tasks: tuple[StartupTaskFactory, ...] = ()
    job_handlers: tuple[JobHandlerSpec, ...] = ()
    permissions: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    locales: tuple[str, ...] = ("ru",)
    dependencies: tuple[str, ...] = ()
    version: str = "1.0.0"


class ModuleRegistry:
    def __init__(self, modules: Iterable[ModuleSpec] = ()) -> None:
        self._modules: dict[str, ModuleSpec] = {}
        for module in modules:
            self.register(module)

    def register(self, spec: ModuleSpec) -> None:
        if not spec.name:
            raise ModuleRegistryError("Имя модуля обязательно")
        if spec.name in self._modules:
            raise ModuleRegistryError(f"Модуль уже зарегистрирован: {spec.name}")
        self._modules[spec.name] = spec

    def register_all(self, specs: Iterable[ModuleSpec]) -> None:
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> ModuleSpec:
        spec = self._modules.get(name)
        if spec is None:
            raise ModuleRegistryError(f"Неизвестный модуль: {name}")
        return spec

    def names(self) -> tuple[str, ...]:
        return tuple(self._modules)

    def all(self) -> tuple[ModuleSpec, ...]:
        return tuple(self._modules.values())

    def __contains__(self, name: object) -> bool:
        return name in self._modules

    def topological_order(self) -> tuple[ModuleSpec, ...]:
        ordered: list[ModuleSpec] = []
        state: dict[str, int] = {}
        path: list[str] = []

        def visit(name: str) -> None:
            current = state.get(name, 0)
            if current == 2:
                return
            if current == 1:
                cycle = " -> ".join([*path[path.index(name):], name])
                raise ModuleRegistryError(f"Цикл зависимостей модулей: {cycle}")
            spec = self._modules.get(name)
            if spec is None:
                raise ModuleRegistryError(f"Неизвестный модуль: {name}")
            state[name] = 1
            path.append(name)
            for dependency in spec.dependencies:
                visit(dependency)
            path.pop()
            state[name] = 2
            ordered.append(spec)

        for module_name in self._modules:
            visit(module_name)
        return tuple(ordered)

    def resolve(self, enabled: Iterable[str]) -> tuple[ModuleSpec, ...]:
        order = self.topological_order()
        requested = list(enabled)
        if not requested:
            return order
        included: set[str] = set()

        def include(name: str) -> None:
            if name in included:
                return
            spec = self._modules.get(name)
            if spec is None:
                raise ModuleRegistryError(f"Неизвестный модуль: {name}")
            included.add(name)
            for dependency in spec.dependencies:
                include(dependency)

        for name in requested:
            include(name)
        return tuple(module for module in order if module.name in included)


def _route_descriptions(routers: Iterable[APIRouter]) -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = []
    for router in routers:
        for route in router.routes:
            if isinstance(route, APIRoute):
                routes.append(
                    {
                        "path": route.path,
                        "methods": sorted(route.methods or ()),
                    },
                )
    return routes


def _task_name(factory: BackgroundTaskFactory) -> str:
    name = getattr(factory, "__name__", None)
    return name if isinstance(name, str) else type(factory).__name__


def serialize_tool_spec(tool: McpToolSpec) -> dict[str, str]:
    return {
        "name": tool.name,
        "scope": tool.scope,
        "description": tool.description,
    }


def serialize_module(spec: ModuleSpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "title": spec.title,
        "version": spec.version,
        "dependencies": list(spec.dependencies),
        "permissions": list(spec.permissions),
        "scopes": list(spec.scopes),
        "locales": list(spec.locales),
        "mcp_tool_specs": [serialize_tool_spec(tool) for tool in spec.mcp_tool_specs],
        "migrations": [
            {"path": migration.path, "revisions": list(migration.revisions)}
            for migration in spec.migrations
        ],
        "background_tasks": [_task_name(task) for task in spec.background_tasks],
        "startup_tasks": [_task_name(task) for task in spec.startup_tasks],
        "job_handlers": [handler.kind for handler in spec.job_handlers],
        "routes": _route_descriptions(spec.routers),
    }
