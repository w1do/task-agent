from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from ..availability import AgentFastMCP
from ..config import Settings
from ..errors import error_code, error_message
from ..registry import MODULES, TOOL_SPECS, visibility_reason
from ..service.base import CrmService
from ..version import SERVER_VERSION, SUPPORTED_CORE


def register(mcp: FastMCP, service: CrmService, settings: Settings) -> None:
    @mcp.tool(
        description=(
            "Что доступно ключу: scopes, режим работы, версия и список доступных и скрытых "
            "инструментов с причинами."
        ),
    )
    async def capabilities() -> dict[str, Any]:
        whoami: dict[str, Any] | None = None
        whoami_error: dict[str, Any] | None = None
        try:
            whoami = await service.whoami()
        except ToolError as exc:
            whoami_error = {"code": error_code(exc), "message": error_message(exc)}
        raw_scopes = whoami.get("scopes") if isinstance(whoami, dict) else None
        scopes = (
            frozenset(str(item) for item in raw_scopes)
            if isinstance(raw_scopes, list)
            else None
        )
        core_version: str | None = None
        try:
            core_version = await service.core_version()
        except ToolError:
            core_version = None
        disabled = frozenset(settings.disabled_modules)
        registered = (
            mcp.registered_tool_names()
            if isinstance(mcp, AgentFastMCP)
            else {spec.name for spec in TOOL_SPECS}
        )
        spec_names = {spec.name for spec in TOOL_SPECS}
        available: list[str] = []
        hidden: list[dict[str, Any]] = []
        for spec in TOOL_SPECS:
            if spec.name not in registered:
                hidden.append(
                    {
                        "name": spec.name,
                        "reason": "config_error",
                        "detail": "not_registered",
                        "module": spec.module,
                    },
                )
                continue
            reason, required_scope = visibility_reason(
                spec,
                scopes=scopes,
                disabled_modules=disabled,
            )
            if reason is None:
                available.append(spec.name)
            else:
                entry: dict[str, Any] = {
                    "name": spec.name,
                    "reason": reason,
                    "module": spec.module,
                }
                if required_scope is not None:
                    entry["required_scope"] = required_scope
                hidden.append(entry)
        for name in sorted(registered - spec_names):
            hidden.append(
                {
                    "name": name,
                    "reason": "config_error",
                    "detail": "missing_metadata",
                },
            )
        return {
            "key": whoami,
            "key_error": whoami_error,
            "scopes": sorted(scopes) if scopes is not None else None,
            "mode": service.mode,
            "version": SERVER_VERSION,
            "server_version": SERVER_VERSION,
            "supported_core": SUPPORTED_CORE,
            "core_version": core_version,
            "modules": {
                "enabled": [module for module in MODULES if module not in disabled],
                "disabled": sorted(disabled),
            },
            "available": available,
            "hidden": hidden,
            "tools": {"available": available, "hidden": hidden},
        }
