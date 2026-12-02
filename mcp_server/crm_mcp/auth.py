"""Incoming client authentication by the static agent key from ENV."""

from __future__ import annotations

import hmac

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .errors import error_payload

AGENT_KEY_HEADER = "x-crm-agent-key"
PUBLIC_PATHS = frozenset({"/health"})


class AgentKeyMiddleware:
    """Reject requests without ``X-CRM-Agent-Key`` or ``Authorization: Bearer <key>``.

    The comparison uses ``hmac.compare_digest`` and neither the expected key nor the
    presented one is ever logged or echoed back.
    """

    def __init__(self, app: ASGIApp, api_key: str) -> None:
        self.app = app
        self._expected = api_key.encode("utf-8")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return
        if not self._authorized(Headers(scope=scope)):
            response = JSONResponse(
                error_payload(
                    "UNAUTHORIZED",
                    "Неверный или отсутствующий ключ агента",
                    {"headers": ["X-CRM-Agent-Key", "Authorization: Bearer <key>"]},
                ),
                status_code=401,
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _authorized(self, headers: Headers) -> bool:
        candidate: str | None = headers.get(AGENT_KEY_HEADER)
        if not candidate:
            scheme, _, token = headers.get("authorization", "").partition(" ")
            if scheme.lower() == "bearer":
                candidate = token.strip()
        if not candidate:
            return False
        return hmac.compare_digest(candidate.encode("utf-8"), self._expected)
