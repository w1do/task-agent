"""Structured tool errors: ``{"error": {"code", "message", "details"}}`` as JSON."""

from __future__ import annotations

import json
from typing import Any, NoReturn

from mcp.server.fastmcp.exceptions import ToolError

CORE_UNAVAILABLE = "CORE_UNAVAILABLE"
CORE_ERROR = "CORE_ERROR"
VERSION_MISMATCH = "VERSION_MISMATCH"


class CoreUnavailableError(ToolError):
    """Network-level failure while talking to the core (mapped to ``CORE_UNAVAILABLE``)."""


def error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details if details is not None else {}}}


def dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def raise_tool_error(code: str, message: str, details: Any = None) -> NoReturn:
    """Abort the tool call with a structured JSON body in the MCP error message."""
    raise ToolError(dumps(error_payload(code, message, details)))


def raise_core_unavailable(message: str, details: Any = None) -> NoReturn:
    raise CoreUnavailableError(dumps(error_payload(CORE_UNAVAILABLE, message, details)))


def raise_core_error(payload: dict[str, Any]) -> NoReturn:
    """Re-raise a core error exactly as the core returned it."""
    raise ToolError(dumps(payload))


def error_code(exc: ToolError) -> str:
    """Extract the machine-readable code from a tool error raised by this module."""
    try:
        payload = json.loads(str(exc))
    except (TypeError, ValueError):
        return CORE_ERROR
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and isinstance(error.get("code"), str):
        return error["code"]
    return CORE_ERROR


def error_message(exc: ToolError) -> str:
    try:
        payload = json.loads(str(exc))
    except (TypeError, ValueError):
        return str(exc)
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    return str(exc)
