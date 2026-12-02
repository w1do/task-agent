"""Thin HTTP client over the CRM core API: no business logic lives here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.fastmcp.exceptions import ToolError

from .config import DEFAULT_CORE_URL, Settings
from .errors import (
    CORE_ERROR,
    CORE_UNAVAILABLE,
    VERSION_MISMATCH,
    CoreUnavailableError,
    error_code,
    error_message,
    raise_core_error,
    raise_core_unavailable,
    raise_tool_error,
)
from .version import SUPPORTED_CORE, matches

AGENT_KEY_HEADER = "X-CRM-Agent-Key"
REQUEST_TIMEOUT = 30.0
PROBE_TIMEOUT = 5.0


@dataclass
class CoreStatus:
    """Result of a live ``GET /api/meta`` probe used by ``/health``."""

    reachable: bool
    version: str | None
    compatible: bool
    error: str | None
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "reachable": self.reachable,
            "version": self.version,
            "compatible": self.compatible,
            "error": self.error,
            "detail": self.detail,
        }


class CoreClient:
    """Sends every call to the core over HTTP with the agent key header."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = (settings.core_url or DEFAULT_CORE_URL).rstrip("/") or DEFAULT_CORE_URL
        headers: dict[str, str] = {}
        api_key = settings.api_key
        if api_key:
            headers[AGENT_KEY_HEADER] = api_key
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            transport=transport,
        )
        self._core_version: str | None = None

    @property
    def base_url(self) -> str:
        return self._base_url

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _send(
        self,
        method: str,
        path: str,
        *,
        params: Any = None,
        json: Any = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        try:
            return await self._client.request(
                method,
                path,
                params=params,
                json=json,
                timeout=timeout or REQUEST_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise_core_unavailable(
                f"Ядро ЦРМ недоступно по адресу {self._base_url}",
                {"core_url": self._base_url, "reason": type(exc).__name__},
            )

    @staticmethod
    def _core_error_payload(response: httpx.Response) -> dict[str, Any] | None:
        try:
            payload = response.json()
        except ValueError:
            return None
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            return {"error": payload["error"]}
        return None

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: Any = None,
        json: Any = None,
        expect: str = "json",
        timeout: float | None = None,
    ) -> Any:
        response = await self._send(method, path, params=params, json=json, timeout=timeout)
        if response.status_code >= 400:
            payload = self._core_error_payload(response)
            if payload is not None:
                raise_core_error(payload)
            raise_tool_error(
                CORE_ERROR,
                f"Ядро вернуло HTTP {response.status_code} на {method} {path}",
                {"status": response.status_code, "path": path},
            )
        if expect == "text":
            return response.text
        if response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            raise_tool_error(
                CORE_ERROR,
                "Ядро вернуло ответ не в формате JSON",
                {"status": response.status_code, "path": path},
            )

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Any = None,
        json: Any = None,
        expect: str = "json",
    ) -> Any:
        """Perform a core call after checking version compatibility."""
        await self._ensure_compatible()
        return await self._call(method, path, params=params, json=json, expect=expect)

    async def meta(self) -> dict[str, Any]:
        payload = await self._call("GET", "/api/meta", timeout=PROBE_TIMEOUT)
        if not isinstance(payload, dict) or not isinstance(payload.get("core_version"), str):
            raise_tool_error(
                CORE_ERROR,
                "Ядро не сообщило версию в GET /api/meta",
                {"path": "/api/meta"},
            )
        return payload

    async def core_version(self) -> str:
        if self._core_version is None:
            meta = await self.meta()
            self._core_version = meta["core_version"]
        return self._core_version

    async def _ensure_compatible(self) -> None:
        version = await self.core_version()
        if not matches(version, SUPPORTED_CORE):
            raise_tool_error(
                VERSION_MISMATCH,
                f"Версия ядра ЦРМ {version} несовместима с сервером MCP",
                {"core_version": version, "supported_core": SUPPORTED_CORE},
            )

    async def probe(self) -> CoreStatus:
        """Live compatibility check for ``/health``; never raises."""
        try:
            meta = await self.meta()
        except CoreUnavailableError as exc:
            return CoreStatus(
                reachable=False,
                version=None,
                compatible=False,
                error=CORE_UNAVAILABLE,
                detail=error_message(exc),
            )
        except ToolError as exc:
            return CoreStatus(
                reachable=True,
                version=None,
                compatible=False,
                error=error_code(exc),
                detail=error_message(exc),
            )
        version = meta["core_version"]
        compatible = matches(version, SUPPORTED_CORE)
        if not compatible:
            self._core_version = None
        return CoreStatus(
            reachable=True,
            version=version,
            compatible=compatible,
            error=None if compatible else VERSION_MISMATCH,
            detail=None if compatible else f"Поддерживаемый диапазон ядра: {SUPPORTED_CORE}",
        )
