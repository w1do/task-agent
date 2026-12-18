from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from crm_core.context import AppContext
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import prompts, resources
from .auth import AgentKeyMiddleware
from .availability import AgentFastMCP, ToolAvailability
from .config import Settings
from .service import CrmService, build_service
from .tools import register_all
from .version import SERVER_VERSION, SUPPORTED_CORE

INSTRUCTIONS = (
    "MCP-сервер data-driven ЦРМ. Вся бизнес-логика, валидация и миграции выполняются сервисным "
    "слоем ядра (режим http по CRM_CORE_URL или embedded в процессе); этот сервер — тонкий "
    "адаптер над сервисами. Любая мутация схемы идёт через "
    "конвейер create_draft/generate_schema_from_text → preview_draft → apply_draft; деструктивные "
    "изменения требуют confirm_destructive=true. Начните с capabilities(), "
    "describe_project(), list_collections() "
    "и ресурса crm://safe-changes. Ошибки инструментов возвращаются как JSON "
    "{error: {code, message, details}}."
)


@dataclass
class CrmServer:
    mcp: FastMCP
    service: CrmService
    settings: Settings

    def http_app(self) -> Starlette:
        return self.mcp.streamable_http_app()

    def protected_app(self, api_key: str) -> AgentKeyMiddleware:
        return AgentKeyMiddleware(self.http_app(), api_key)

    async def aclose(self) -> None:
        await self.service.aclose()


def build_server(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    core_ctx: AppContext | None = None,
) -> CrmServer:
    service = build_service(settings, transport=transport, core_ctx=core_ctx)
    mcp = AgentFastMCP(
        name="crm-mcp",
        instructions=INSTRUCTIONS,
        host=settings.host,
        port=settings.port,
    )
    mcp.availability = ToolAvailability(service, settings)
    register_all(mcp, service, settings)
    resources.register(mcp, service)
    prompts.register(mcp)
    _register_health(mcp, service)
    return CrmServer(mcp=mcp, service=service, settings=settings)


def _register_health(mcp: FastMCP, service: CrmService) -> None:
    async def health(_request: Request) -> Response:
        status = await service.probe()
        healthy = status.reachable and status.compatible
        payload: dict[str, Any] = {
            "status": "ok" if healthy else "degraded",
            "server": {
                "name": "crm-mcp",
                "version": SERVER_VERSION,
                "supported_core": SUPPORTED_CORE,
            },
            "core": {"url": service.core_url, **status.to_dict()},
        }
        return JSONResponse(payload, status_code=200 if healthy else 503)

    mcp.custom_route("/health", methods=["GET"])(health)
