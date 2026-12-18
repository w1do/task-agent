from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import jwt

from .config import Settings
from .errors import Unauthorized
from .tenancy import DEFAULT_TENANT_ID

if TYPE_CHECKING:
    from .services.audit import Actor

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
    session_id: str | None = None,
) -> tuple[str, int]:
    ttl = ttl_seconds or settings.token_ttl_seconds
    now = datetime.now(UTC)
    payload = {
        "sub": email,
        "uid": user_id,
        "typ": "user",
        "jti": secrets.token_hex(16),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    if session_id is not None:
        payload["sid"] = session_id
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm="HS256")
    return token, ttl


def decode_access_token(settings: Settings, token: str) -> dict[str, object]:
    try:
        return jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise Unauthorized("Некорректный или истёкший токен", details={"reason": str(exc)}) from exc


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    prefix = f"crm_{secrets.token_hex(6)}"
    secret = secrets.token_urlsafe(32)
    raw = f"{prefix}_{secret}"
    return raw, prefix, hash_secret(raw)


def generate_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hash_secret(raw)


def generate_reset_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_secret(raw)


@dataclass(frozen=True)
class Principal:
    actor_type: str
    actor_id: str
    is_superadmin: bool
    tenant_id: int = DEFAULT_TENANT_ID
    user_id: int | None = None
    email: str | None = None
    display_name: str | None = None
    scopes: frozenset[str] | None = None
    key_id: int | None = None
    legacy_key: bool = False
    session_id: str | None = None
    locale: str | None = None

    def has_scope(self, required: str) -> bool:
        if self.scopes is None:
            return True
        if required in self.scopes:
            return True
        parts = required.split(":")
        if len(parts) == 3 and parts[0] == "records":
            return f"{parts[0]}:{parts[1]}:*" in self.scopes
        return False

    @property
    def actor(self) -> Actor:
        from .services.audit import Actor

        return Actor(
            actor_type=self.actor_type,
            actor_id=self.actor_id,
            tenant_id=self.tenant_id,
            key_id=self.key_id,
            legacy_key=self.legacy_key,
        )
