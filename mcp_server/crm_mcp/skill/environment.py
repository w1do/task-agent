from __future__ import annotations

from dataclasses import dataclass

import httpx

from ..config import DEFAULT_CORE_URL, Settings
from ..core_client import AGENT_KEY_HEADER
from ..errors import CORE_UNAVAILABLE
from ..version import SERVER_VERSION, SUPPORTED_CORE

HEALTH_TIMEOUT = 3.0
META_TIMEOUT = 5.0
WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", ""})


@dataclass(frozen=True)
class Environment:
    source: str
    server_version: str
    supported_core: str
    core_version: str | None = None
    core_reachable: bool = False
    core_error: str | None = None
    core_url: str = DEFAULT_CORE_URL

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "core_url": self.core_url,
            "core_reachable": self.core_reachable,
            "core_error": self.core_error,
            "server_version": self.server_version,
            "supported_core": self.supported_core,
            "core_version": self.core_version,
        }


def mcp_url(settings: Settings) -> str:
    return f"http://{settings.host}:{settings.port}/mcp"


def mcp_health_url(settings: Settings) -> str:
    host = settings.host if settings.host not in WILDCARD_HOSTS else "127.0.0.1"
    return f"http://{host}:{settings.port}/health"


def _agent_headers(settings: Settings) -> dict[str, str]:
    api_key = settings.api_key
    return {AGENT_KEY_HEADER: api_key} if api_key else {}


async def probe_environment(settings: Settings) -> Environment:
    if settings.mode == "embedded":
        from ..service import build_service

        service = build_service(settings)
        try:
            status = await service.probe()
            version = status.version if status.reachable else None
            return Environment(
                source="embedded",
                server_version=SERVER_VERSION,
                supported_core=SUPPORTED_CORE,
                core_version=version,
                core_reachable=status.reachable,
                core_error=status.error,
                core_url="embedded",
            )
        finally:
            await service.aclose()
    core_url = (settings.core_url or DEFAULT_CORE_URL).rstrip("/")
    async with httpx.AsyncClient(timeout=META_TIMEOUT) as http:
        try:
            response = await http.get(mcp_health_url(settings), timeout=HEALTH_TIMEOUT)
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            payload = None
        if (
            isinstance(payload, dict)
            and isinstance(payload.get("server"), dict)
            and isinstance(payload.get("core"), dict)
        ):
            core = payload["core"]
            version = core.get("version")
            return Environment(
                source="mcp-health",
                server_version=str(payload["server"].get("version") or SERVER_VERSION),
                supported_core=str(payload["server"].get("supported_core") or SUPPORTED_CORE),
                core_version=version if isinstance(version, str) else None,
                core_reachable=bool(core.get("reachable")) and isinstance(version, str),
                core_error=core.get("error"),
                core_url=core_url,
            )

        try:
            response = await http.get(f"{core_url}/api/meta", headers=_agent_headers(settings))
            meta = response.json()
        except (httpx.HTTPError, ValueError):
            meta = None
        if isinstance(meta, dict) and isinstance(meta.get("core_version"), str):
            return Environment(
                source="core-meta",
                server_version=SERVER_VERSION,
                supported_core=SUPPORTED_CORE,
                core_version=meta["core_version"],
                core_reachable=True,
                core_url=core_url,
            )

    return Environment(
        source="none",
        server_version=SERVER_VERSION,
        supported_core=SUPPORTED_CORE,
        core_error=CORE_UNAVAILABLE,
        core_url=core_url,
    )
