from __future__ import annotations

import json
from typing import Any, NoReturn

from mcp.server.fastmcp.exceptions import ToolError

CORE_UNAVAILABLE = "CORE_UNAVAILABLE"
CORE_ERROR = "CORE_ERROR"
VERSION_MISMATCH = "VERSION_MISMATCH"


class CoreUnavailableError(ToolError):
    pass


def error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details if details is not None else {}}}


def dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def raise_tool_error(code: str, message: str, details: Any = None) -> NoReturn:
    raise ToolError(dumps(error_payload(code, message, details)))


def raise_core_unavailable(message: str, details: Any = None) -> NoReturn:
    raise CoreUnavailableError(dumps(error_payload(CORE_UNAVAILABLE, message, details)))


def raise_core_error(payload: dict[str, Any]) -> NoReturn:
    error = payload.get("error")
    if isinstance(error, dict) and error.get("code") == "FORBIDDEN_SCOPE":
        payload = {
            **payload,
            "error": {**error, "code": "forbidden_scope"},
        }
    raise ToolError(dumps(payload))


def error_code(exc: ToolError) -> str:
    try:
        payload = json.loads(str(exc))
    except (TypeError, ValueError):
        return CORE_ERROR
    error = payload.get("error") if isinstance(payload, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else CORE_ERROR


def error_message(exc: ToolError) -> str:
    try:
        payload = json.loads(str(exc))
    except (TypeError, ValueError):
        return str(exc)
    error = payload.get("error") if isinstance(payload, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return message if isinstance(message, str) else str(exc)
