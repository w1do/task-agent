from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from ..errors import raise_tool_error

LIST_LIMIT_MAX = 200


def clamp_limit(limit: int, maximum: int = LIST_LIMIT_MAX) -> int:
    return min(max(limit, 1), maximum)


def encode_cursor(offset: int) -> str:
    payload = json.dumps({"o": offset}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if cursor is None or cursor == "":
        return 0
    try:
        padding = "=" * (-len(cursor) % 4)
        payload = base64.urlsafe_b64decode(cursor + padding)
        body = json.loads(payload.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise_tool_error(
            "VALIDATION_ERROR",
            "Невалидный курсор",
            {"code": "invalid_cursor"},
        )
        raise AssertionError from exc
    if not isinstance(body, dict):
        raise_tool_error("VALIDATION_ERROR", "Невалидный курсор", {"code": "invalid_cursor"})
    offset = body.get("o")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise_tool_error("VALIDATION_ERROR", "Невалидный курсор", {"code": "invalid_cursor"})
    return offset


def next_cursor(offset: int, returned: int, total: int) -> str | None:
    if offset + returned < total:
        return encode_cursor(offset + returned)
    return None


def slice_local(
    items: list[Any],
    *,
    cursor: str | None,
    limit: int,
) -> tuple[list[Any], int, int, str | None, int]:
    bounded = clamp_limit(limit)
    offset = decode_cursor(cursor)
    page = items[offset : offset + bounded]
    return page, len(items), bounded, next_cursor(offset, len(page), len(items)), offset
