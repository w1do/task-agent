from __future__ import annotations

import pytest
from helpers import error_code

pytestmark = pytest.mark.anyio


async def test_backup_tools_through_mcp(stack):
    created = await stack.call("backup_create")
    backup_id = created["id"]
    assert created["kind"] == "sqlite"
    assert created["size"] > 0
    assert len(created["sha256"]) == 64

    listed = await stack.call("backup_list")
    assert [item["id"] for item in listed["items"]] == [backup_id]
    assert listed["total"] == 1

    verified = await stack.call("backup_verify", {"backup_id": backup_id})
    assert verified["ok"] is True
    assert verified["id"] == backup_id
    assert "records" in verified["table_counts"]

    audit = await stack.call("get_audit_log", {"operation": "backup.create"})
    assert audit["items"]
    assert audit["items"][0]["actor_type"] == "agent"
    assert audit["items"][0]["target"] == f"backup:{backup_id}"

    is_error, text = await stack.call_raw("backup_restore", {"backup_id": backup_id})
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"

    restored = await stack.call("backup_restore", {"backup_id": backup_id, "confirm": True})
    assert restored["id"] == backup_id

    restore_audit = await stack.call("get_audit_log", {"operation": "backup.restore"})
    assert restore_audit["items"]
    assert restore_audit["items"][0]["details"]["backup"]["id"] == backup_id
