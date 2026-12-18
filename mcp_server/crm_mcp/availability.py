from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import Tool as MCPTool

from .config import Settings
from .errors import dumps, error_code, error_payload, raise_tool_error
from .registry import (
    TOOL_SPEC_BY_NAME,
    ToolSpec,
    visibility_reason,
)
from .service.base import CrmService


@dataclass
class AvailabilityState:
    loaded: bool = False
    scopes: frozenset[str] | None = None
    whoami: dict[str, Any] | None = None
    core_error: str | None = None


class ToolAvailability:
    def __init__(self, service: CrmService, settings: Settings) -> None:
        self._service = service
        self._settings = settings
        self._state = AvailabilityState()
        self._disabled = frozenset(settings.disabled_modules)

    async def load(self) -> AvailabilityState:
        if self._state.loaded:
            return self._state
        self._state.loaded = True
        if not self._settings.api_key:
            return self._state
        try:
            whoami = await self._service.whoami()
        except ToolError as exc:
            self._state.core_error = error_code(exc)
            return self._state
        self._state.whoami = whoami
        raw_scopes = whoami.get("scopes")
        if isinstance(raw_scopes, list):
            self._state.scopes = frozenset(str(item) for item in raw_scopes)
        return self._state

    async def reason(self, name: str) -> tuple[str | None, str | None, ToolSpec | None]:
        spec = TOOL_SPEC_BY_NAME.get(name)
        if spec is None:
            return "config_error", "unknown_tool", None
        state = await self.load()
        reason, required_scope = visibility_reason(
            spec,
            scopes=state.scopes,
            disabled_modules=self._disabled,
        )
        if reason is not None:
            return reason, required_scope, spec
        return None, None, spec

    async def visible_tool_names(self, names: set[str]) -> set[str]:
        visible: set[str] = set()
        for name in names:
            reason, _required, spec = await self.reason(name)
            if spec is not None and reason is None:
                visible.add(name)
        return visible


class AgentFastMCP(FastMCP):
    availability: ToolAvailability | None = None

    def registered_tool_names(self) -> set[str]:
        return {tool.name for tool in self._tool_manager.list_tools()}

    async def list_tools(self) -> list[MCPTool]:
        tools = await super().list_tools()
        availability = self.availability
        if availability is None:
            return tools
        names = await availability.visible_tool_names({tool.name for tool in tools})
        return [tool for tool in tools if tool.name in names]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        availability = self.availability
        if availability is not None:
            reason, required_scope, spec = await availability.reason(name)
            if reason == "missing_scope":
                if spec is not None and spec.scope and ":{collection}" in spec.scope:
                    return await super().call_tool(name, arguments)
                state = availability._state
                scopes = sorted(state.scopes) if state.scopes is not None else []
                raise_tool_error(
                    "forbidden_scope",
                    "Недостаточно прав ключа агента",
                    {"required_scope": required_scope, "scopes": scopes},
                )
            if reason == "module_disabled":
                raise ToolError(
                    dumps(
                        error_payload(
                            "MODULE_DISABLED",
                            "Модуль инструмента выключен конфигурацией",
                            {"tool": name},
                        ),
                    ),
                )
            if reason == "config_error":
                raise ToolError(
                    dumps(
                        error_payload(
                            "CONFIG_ERROR",
                            "Инструмент не настроен в реестре",
                            {"tool": name},
                        ),
                    ),
                )
        return await super().call_tool(name, arguments)
