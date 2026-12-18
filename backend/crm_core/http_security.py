from __future__ import annotations

import hashlib
import ipaddress
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import Settings
from .errors import error_body
from .logging import current_trace_id


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after: int
    remaining: int


class RateLimiter(Protocol):
    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> RateLimitDecision: ...


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._entries: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> RateLimitDecision:
        moment = time.monotonic() if now is None else now
        boundary = moment - window_seconds
        with self._lock:
            bucket = self._entries.setdefault(key, deque())
            while bucket and bucket[0] <= boundary:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - moment + 0.999))
                return RateLimitDecision(False, retry_after, 0)
            bucket.append(moment)
            remaining = max(0, limit - len(bucket))
            return RateLimitDecision(True, 0, remaining)

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()


class TrustedProxies:
    def __init__(self, entries: Sequence[str]) -> None:
        self._names: set[str] = set()
        self._networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw in entries:
            entry = raw.strip().lower()
            if not entry:
                continue
            self._names.add(entry)
            try:
                self._networks.append(ipaddress.ip_network(entry, strict=False))
            except ValueError:
                continue

    def contains(self, value: str) -> bool:
        normalized = value.strip().lower()
        if not normalized:
            return False
        if normalized in self._names:
            return True
        try:
            address = ipaddress.ip_address(normalized)
        except ValueError:
            return False
        return any(address in network for network in self._networks)

    def resolve(self, peer: str | None, forwarded_for: str | None) -> str:
        direct = (peer or "unknown").strip() or "unknown"
        if not forwarded_for or not self.contains(direct):
            return direct
        candidates = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        for candidate in reversed(candidates):
            if not _valid_ip(candidate):
                continue
            if self.contains(candidate):
                continue
            return candidate
        for candidate in candidates:
            if _valid_ip(candidate):
                return candidate
        return direct


def _valid_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def sanitize_header_value(value: str, *, max_length: int = 128) -> str:
    cleaned = "".join(character for character in value if 32 <= ord(character) < 127)
    return cleaned.strip()[:max_length]


def client_ip(scope: Scope, trusted: TrustedProxies) -> str:
    headers = Headers(scope=scope)
    client = scope.get("client")
    peer = str(client[0]) if isinstance(client, tuple | list) and client else None
    return trusted.resolve(peer, headers.get("x-forwarded-for"))


def _subject_key(headers: Headers) -> str | None:
    raw = headers.get("x-crm-agent-key") or headers.get("x-api-key")
    if not raw:
        authorization = headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer":
            raw = token.strip()
    if not raw:
        return None
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"subject:{digest}"


def _login_limit_path(path: str) -> str | None:
    if path in {"/api/auth/login", "/api/auth/refresh"}:
        return "login"
    if path in {
        "/api/auth/reset-password",
        "/api/auth/password/reset",
    }:
        return "reset"
    return None


def error_response(
    code: str,
    message: str,
    *,
    status_code: int,
    details: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        error_body(code, message, details or {}, current_trace_id()),
        status_code=status_code,
        headers=headers,
    )


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.limit = settings.max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        declared = headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > self.limit:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                pass
        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body") or b""
            total += len(chunk)
            if total > self.limit:
                await self._reject(scope, receive, send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False

        async def replay_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            "PAYLOAD_TOO_LARGE",
            "Тело запроса превышает допустимый размер",
            status_code=413,
            details={"max_body_bytes": self.limit},
        )
        await response(scope, receive, send)


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        limiter: RateLimiter,
    ) -> None:
        self.app = app
        self.settings = settings
        self.limiter = limiter
        self.trusted = TrustedProxies(settings.trusted_proxies)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        path = str(scope.get("path", ""))
        ip = client_ip(scope, self.trusted)
        window = self.settings.rate_limit_window_seconds
        checks: list[tuple[str, int]] = [
            (f"ip:{ip}", self.settings.rate_limit_ip_requests),
        ]
        subject = _subject_key(headers)
        if subject is not None:
            checks.append((subject, self.settings.rate_limit_subject_requests))
        special = _login_limit_path(path)
        if special == "login":
            checks.append((f"login:{ip}", self.settings.rate_limit_login_requests))
        elif special == "reset":
            checks.append((f"reset:{ip}", self.settings.rate_limit_reset_requests))
        retry_after = 0
        for key, limit in checks:
            decision = self.limiter.check(key, limit=limit, window_seconds=window)
            if not decision.allowed:
                retry_after = max(retry_after, decision.retry_after)
        if retry_after:
            response = error_response(
                "RATE_LIMITED",
                "Превышен лимит запросов",
                status_code=429,
                details={"retry_after_seconds": retry_after},
                headers={"Retry-After": str(retry_after)},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
