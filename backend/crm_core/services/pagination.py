from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

from ..errors import ValidationError

CURSOR_VERSION = 1


@dataclass(frozen=True)
class CursorState:
    collection_id: int
    sort: str
    trash: bool
    values: list[Any]


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign(secret: str, payload: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    return _b64encode(digest)


def encode_cursor(secret: str, state: CursorState) -> str:
    body = {
        "v": CURSOR_VERSION,
        "c": state.collection_id,
        "s": state.sort,
        "t": state.trash,
        "k": state.values,
    }
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"{_b64encode(payload)}.{_sign(secret, payload)}"


def _invalid(reason: str) -> ValidationError:
    return ValidationError(
        "Невалидный курсор",
        details={"code": "invalid_cursor", "reason": reason},
    )


def decode_cursor(
    secret: str,
    token: str,
    *,
    collection_id: int,
    sort: str,
    trash: bool,
    key_count: int,
) -> list[Any]:
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise _invalid("format")
    try:
        payload = _b64decode(parts[0])
        signature = _b64decode(parts[1])
    except (binascii.Error, ValueError) as exc:
        raise _invalid("encoding") from exc
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise _invalid("signature")
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid("payload") from exc
    if not isinstance(body, dict):
        raise _invalid("payload")
    if body.get("v") != CURSOR_VERSION:
        raise _invalid("version")
    if body.get("c") != collection_id:
        raise _invalid("collection")
    if body.get("s") != sort:
        raise _invalid("sort")
    if body.get("t") != trash:
        raise _invalid("trash")
    values = body.get("k")
    if not isinstance(values, list) or len(values) != key_count:
        raise _invalid("keys")
    for value in values:
        if value is not None and not isinstance(value, (int, float, str, bool)):
            raise _invalid("keys")
    return values
