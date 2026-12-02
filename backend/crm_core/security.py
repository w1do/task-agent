"""Password hashing, JWT issuing/decoding and the request principal model."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from .config import Settings
from .errors import Unauthorized

PBKDF2_ITERATIONS = 260_000
_HASH_PREFIX = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "$".join(
        (
            _HASH_PREFIX,
            str(PBKDF2_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        ),
    )


def verify_password(password: str, password_hash: str) -> bool:
    try:
        prefix, iterations, salt_b64, digest_b64 = password_hash.split("$")
        if prefix != _HASH_PREFIX:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def create_access_token(
    settings: Settings,
    *,
    user_id: int,
    email: str,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    ttl = ttl_seconds or settings.token_ttl_seconds
    now = datetime.now(UTC)
    payload = {
        "sub": email,
        "uid": user_id,
        "typ": "user",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm="HS256")
    return token, ttl


def decode_access_token(settings: Settings, token: str) -> dict[str, object]:
    try:
        return jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise Unauthorized("Некорректный или истёкший токен", details={"reason": str(exc)}) from exc


@dataclass(frozen=True)
class Principal:
    """Authenticated actor: a human user (JWT) or the MCP agent (API key)."""

    actor_type: str
    actor_id: str
    is_superadmin: bool
    user_id: int | None = None
    email: str | None = None
    display_name: str | None = None

    @property
    def actor(self):  # noqa: ANN201 - lazy import avoids a services->security cycle
        from .services.audit import Actor

        return Actor(actor_type=self.actor_type, actor_id=self.actor_id)
