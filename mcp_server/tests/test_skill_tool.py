"""MCP tool ``check_skill_compatibility``: same verdict as ``crm-mcp skill check``."""

from __future__ import annotations

import pytest
from helpers import error_payload

pytestmark = pytest.mark.anyio


async def test_compatible_package_is_accepted(stack):
    result = await stack.call(
        "check_skill_compatibility",
        {"skill_version": "0.1.0", "core_version": "0.1.0"},
    )
    assert result["compatible"] is True
    assert result["skill"] == "0.1.0"
    assert result["server"] == "0.1.0"
    assert result["core"] == "0.1.0"
    assert result["supported_core"] == ">=0.1.0,<0.2.0"
    assert result["message"]


async def test_incompatible_skill_version_is_rejected(stack):
    is_error, text = await stack.call_raw(
        "check_skill_compatibility",
        {"skill_version": "0.2.0", "core_version": "0.1.0"},
    )
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "SKILL_VERSION_MISMATCH"
    assert payload["error"]["details"] == {"skill": "0.2.0", "server": "0.1.0", "core": "0.1.0"}


async def test_incompatible_core_version_is_rejected(stack):
    is_error, text = await stack.call_raw(
        "check_skill_compatibility",
        {"skill_version": "0.1.0", "core_version": "0.3.0"},
    )
    assert is_error
    payload = error_payload(text)
    assert payload["error"]["code"] == "SKILL_VERSION_MISMATCH"
    assert set(payload["error"]["details"]) == {"skill", "server", "core"}
