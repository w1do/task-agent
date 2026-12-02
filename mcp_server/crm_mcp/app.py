"""Assembly of the MCP server: tools, resources, prompts, health check and ASGI app."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import prompts, resources
from .auth import AgentKeyMiddleware
from .config import Settings
from .core_client import CoreClient
from .tools import register_all
from .version import SERVER_VERSION, SUPPORTED_CORE

INSTRUCTIONS = (
    "MCP-сервер data-driven ЦРМ. Вся бизнес-логика, валидация и миграции выполняются ядром "
    "(FastAPI); этот сервер — тонкая обёртка над его HTTP API. Любая мутация схемы идёт через "
    "конвейер create_draft/generate_schema_from_text → preview_draft → apply_draft; деструктивные "
    "изменения требуют confirm_destructive=true. Начните с describe_project(), list_collections() "
    "и ресурса crm://safe-changes. Ошибки инструментов возвращаются как JSON "
    "{error: {code, message, details}}."
)


@dataclass
class CrmServer:
    """The MCP server together with its settings and core HTTP client."""

    mcp: FastMCP
    client: CoreClient
    settings: Settings

    def http_app(self) -> Starlette:
        """ASGI-приложение с транспортом streamable HTTP и открытым ``/health``."""
        return self.mcp.streamable_http_app()

    def protected_app(self, api_key: str) -> AgentKeyMiddleware:
        """ASGI-приложение с обязательным ключом агента для всех путей, кроме ``/health``."""
        return AgentKeyMiddleware(self.http_app(), api_key)

    async def aclose(self) -> None:
        await self.client.aclose()


def build_server(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CrmServer:
    """Build the server; ``transport`` replaces the network layer in tests."""
    client = CoreClient(settings, transport=transport)
    mcp = FastMCP(
        name="crm-mcp",
        instructions=INSTRUCTIONS,
        host=settings.host,
        port=settings.port,
    )
    register_all(mcp, client)
    resources.register(mcp, client)
    prompts.register(mcp)
    _register_health(mcp, client)
    return CrmServer(mcp=mcp, client=client, settings=settings)


def _register_health(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> Response:
        status = await client.probe()
        healthy = status.reachable and status.compatible
        payload: dict[str, Any] = {
            "status": "ok" if healthy else "degraded",
            "server": {
                "name": "crm-mcp",
                "version": SERVER_VERSION,
                "supported_core": SUPPORTED_CORE,
            },
            "core": {"url": client.base_url, **status.to_dict()},
        }
        return JSONResponse(payload, status_code=200 if healthy else 503)
