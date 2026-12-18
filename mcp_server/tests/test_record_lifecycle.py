from __future__ import annotations

import pytest
from helpers import error_code

pytestmark = pytest.mark.anyio


async def _create_deals(stack) -> None:
    created = await stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    )
    await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})


async def test_soft_delete_trash_restore_and_purge_tools(stack) -> None:
    await _create_deals(stack)
    record = await stack.call("create_record", {"slug": "deals", "data": {"title": "Сделка"}})
    record_id = record["id"]
    deleted = await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    assert deleted == {"deleted": True, "slug": "deals", "record_id": record_id}
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 0
    trash = await stack.call("list_trash", {"slug": "deals"})
    assert trash["total"] == 1
    assert trash["items"][0]["deleted_by"] == "agent"

    restored = await stack.call("restore_record", {"slug": "deals", "record_id": record_id})
    assert restored["data"]["title"] == "Сделка"
    assert (await stack.call("list_records", {"slug": "deals"}))["total"] == 1

    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    is_error, text = await stack.call_raw(
        "purge_record",
        {"slug": "deals", "record_id": record_id},
    )
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"
    assert (await stack.call("list_trash", {"slug": "deals"}))["total"] == 1

    purged = await stack.call(
        "purge_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    assert purged["purged"] is True
    assert (await stack.call("list_trash", {"slug": "deals"}))["total"] == 0
    audit = await stack.call("get_audit_log", {"operation": "record.purge"})
    assert audit["items"]
    assert audit["items"][0]["actor_type"] == "agent"


async def test_record_versions_and_rollback_tools(stack) -> None:
    await _create_deals(stack)
    record = await stack.call("create_record", {"slug": "deals", "data": {"title": "Старая"}})
    record_id = record["id"]
    updated = await stack.call(
        "update_record",
        {"slug": "deals", "record_id": record_id, "data": {"title": "Новая"}},
    )
    assert updated["data"]["title"] == "Новая"
    versions = await stack.call("record_versions", {"slug": "deals", "record_id": record_id})
    assert versions["current_version"] == 2
    assert versions["items"][0]["before"] == {"title": "Старая"}
    assert versions["items"][0]["after"] == {"title": "Новая"}

    is_error, text = await stack.call_raw(
        "rollback_record_version",
        {"slug": "deals", "record_id": record_id, "version": 1},
    )
    assert is_error is True
    assert error_code(text) == "CONFIRMATION_REQUIRED"

    rolled_back = await stack.call(
        "rollback_record_version",
        {"slug": "deals", "record_id": record_id, "version": 1, "confirm": True},
    )
    assert rolled_back["data"]["title"] == "Старая"
    latest = await stack.call("record_versions", {"slug": "deals", "record_id": record_id})
    assert latest["current_version"] == 3
    assert latest["items"][0]["operation"] == "rollback"


async def test_expand_parameter_resolves_relations(stack) -> None:
    companies = await stack.call(
        "create_collection",
        {
            "slug": "companies",
            "name": "Компании",
            "fields": [
                {"key": "title", "label": "Название", "type": "text"},
                {"key": "phone", "label": "Телефон", "type": "text"},
            ],
        },
    )
    await stack.call("apply_draft", {"draft_id": companies["draft"]["id"]})
    deals = await stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [
                {"key": "title", "label": "Название", "type": "text"},
                {
                    "key": "company",
                    "label": "Компания",
                    "type": "ref",
                    "config": {"target": "companies", "on_delete": "set_null"},
                },
                {
                    "key": "company_phone",
                    "label": "Телефон компании",
                    "type": "lookup",
                    "config": {"ref": "company", "field": "phone"},
                },
            ],
        },
    )
    await stack.call("apply_draft", {"draft_id": deals["draft"]["id"]})
    company = await stack.call(
        "create_record",
        {"slug": "companies", "data": {"title": "Компания", "phone": "+70000000000"}},
    )
    deal = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка", "company": company["id"]}},
    )
    assert deal["data"]["company_phone"] == "+70000000000"

    listed = await stack.call(
        "list_records",
        {"slug": "deals", "expand": ["company"]},
    )
    assert listed["items"][0]["expanded"]["company"]["id"] == company["id"]
    fetched = await stack.call(
        "get_record",
        {"slug": "deals", "record_id": deal["id"], "expand": ["company"]},
    )
    assert fetched["expanded"]["company"]["data"]["title"] == "Компания"
