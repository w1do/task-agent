from __future__ import annotations

import base64

import pytest
from helpers import Stack, open_stack

pytestmark = pytest.mark.anyio


async def _call_new_tools(stack: Stack) -> dict[str, object]:
    results: dict[str, object] = {}
    contact = await stack.call("create_contact", {"data": {"name": "Клиент", "email": "c@example.com"}})
    contact_id = int(contact["id"])

    uploaded = await stack.call(
        "upload_attachment",
        {
            "entity_type": "contact",
            "entity_id": contact_id,
            "filename": "note.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(b"hello").decode("ascii"),
        },
    )
    results["attachment"] = uploaded["filename"]
    listed = await stack.call(
        "list_attachments",
        {"entity_type": "contact", "entity_id": contact_id},
    )
    results["attachments_total"] = listed["total"]
    link = await stack.call(
        "create_attachment_download_link",
        {"attachment_id": uploaded["id"]},
    )
    results["download_path"] = str(link["path"]).split("?", 1)[0]
    deleted = await stack.call(
        "delete_attachment",
        {"attachment_id": uploaded["id"], "confirm": True},
    )
    results["attachment_deleted"] = deleted["deleted"]

    csv_content = "name,email\nАнна,anna@example.com\n".encode()
    imported = await stack.call(
        "import_start",
        {
            "entity_type": "contact",
            "filename": "contacts.csv",
            "content_base64": base64.b64encode(csv_content).decode("ascii"),
            "mapping": {"name": "name", "email": "email"},
        },
    )
    results["import_created"] = imported["created_rows"]
    status = await stack.call("import_status", {"import_id": imported["id"]})
    results["import_status"] = status["status"]
    exported = await stack.call("export", {"entity_type": "contact", "format": "csv"})
    results["export_has_content"] = bool(exported["content_base64"])

    duplicate = await stack.call(
        "create_contact",
        {"data": {"name": "Дубль", "email": "dup@example.com", "phone": "+79990000001"}},
    )
    await stack.call(
        "update_contact",
        {"contact_id": contact_id, "data": {"phone": "+79990000001"}},
    )
    found = await stack.call("find_duplicates", {"entity_type": "contact"})
    results["duplicate_groups"] = found["total"]
    merged = await stack.call(
        "merge_duplicates",
        {
            "entity_type": "contact",
            "primary_id": contact_id,
            "duplicate_id": duplicate["id"],
            "confirm": True,
        },
    )
    results["merged_into"] = merged["duplicate"]["merged_into_id"]
    merges = await stack.call("list_merges", {"entity_type": "contact"})
    results["merges_total"] = merges["total"]

    created = await stack.call(
        "create_webhook",
        {
            "data": {
                "name": "Hooks",
                "url": "http://127.0.0.1/hook",
                "events": ["contact.created"],
            }
        },
    )
    results["webhook_has_secret"] = bool(created["secret"])
    fetched = await stack.call("get_webhook", {"webhook_id": created["id"]})
    results["webhook_name"] = fetched["name"]
    updated = await stack.call(
        "update_webhook",
        {"webhook_id": created["id"], "data": {"enabled": False}},
    )
    results["webhook_enabled"] = updated["enabled"]
    webhooks = await stack.call("list_webhooks")
    results["webhooks_total"] = webhooks["total"]
    deliveries = await stack.call("list_webhook_deliveries")
    results["deliveries_total"] = deliveries["total"]
    await stack.call("delete_webhook", {"webhook_id": created["id"], "confirm": True})
    results["webhooks_after_delete"] = (await stack.call("list_webhooks"))["total"]

    automation = await stack.call(
        "create_automation",
        {
            "data": {
                "name": "Правило",
                "trigger_event": "contact.created",
                "conditions": {},
                "actions": [
                    {
                        "type": "notify_user",
                        "recipient": "admin@example.com",
                        "title": "Привет",
                    }
                ],
            }
        },
    )
    fetched_automation = await stack.call(
        "get_automation",
        {"automation_id": automation["id"]},
    )
    results["automation_name"] = fetched_automation["name"]
    updated_automation = await stack.call(
        "update_automation",
        {"automation_id": automation["id"], "data": {"enabled": False}},
    )
    results["automation_enabled"] = updated_automation["enabled"]
    results["automations_total"] = (await stack.call("list_automations"))["total"]
    results["runs_total"] = (await stack.call("list_automation_runs"))["total"]
    await stack.call("delete_automation", {"automation_id": automation["id"], "confirm": True})
    results["automations_after_delete"] = (await stack.call("list_automations"))["total"]

    funnel = await stack.call("report_funnel")
    results["funnel_stages"] = len(funnel["stages"])
    conversion = await stack.call("report_conversion", {"bucket": "month"})
    results["conversion_created"] = conversion["total"]["created"]
    revenue = await stack.call("report_revenue", {"bucket": "month"})
    results["revenue_items"] = revenue["items"]
    managers = await stack.call("report_managers")
    results["managers_total"] = managers["total"]
    overdue = await stack.call("report_overdue_tasks")
    results["overdue_total"] = overdue["total"]
    return results


@pytest.mark.parametrize("mode", ["http", "embedded"])
async def test_new_domain_tools_work_in_mode(tmp_path, mode: str) -> None:
    async with open_stack(
        tmp_path,
        mode=mode,
        core_extra={
            "task_queue_worker_enabled": False,
            "webhook_allow_private": True,
            "attachments_dir": tmp_path / "attachments",
        },
    ) as stack:
        results = await _call_new_tools(stack)
    assert results["attachment"] == "note.txt"
    assert results["attachments_total"] == 1
    assert results["attachment_deleted"] is True
    assert results["download_path"] == "/api/crm/attachments/1/download"
    assert results["import_created"] == 1
    assert results["import_status"] == "completed"
    assert results["export_has_content"] is True
    assert results["duplicate_groups"] >= 1
    assert results["merged_into"] is not None
    assert results["merges_total"] == 1
    assert results["webhook_has_secret"] is True
    assert results["webhook_name"] == "Hooks"
    assert results["webhook_enabled"] is False
    assert results["webhooks_total"] == 1
    assert results["webhooks_after_delete"] == 0
    assert results["automation_name"] == "Правило"
    assert results["automation_enabled"] is False
    assert results["automations_total"] == 1
    assert results["automations_after_delete"] == 0
    assert results["funnel_stages"] >= 1
    assert results["conversion_created"] >= 0
    assert isinstance(results["revenue_items"], list)
    assert results["managers_total"] >= 0
    assert results["overdue_total"] >= 0
