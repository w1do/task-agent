from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.anyio

PROMPT = "Создай коллекцию Сделки: название, сумма, телефон"


async def test_agent_builds_section_and_works_with_records(stack):
    generated = await stack.call("generate_schema_from_text", {"prompt": PROMPT})
    draft = generated["draft"]
    assert generated["applied"] is False
    assert draft["status"] == "pending"
    assert generated["preview"]["classification"] == "additive"
    assert any(call.startswith("apply_draft(") for call in generated["next_steps"])
    slug = draft["operations"][0]["slug"]

    preview = await stack.call("preview_draft", {"draft_id": draft["id"]})
    assert preview["preview"]["classification"] == "additive"
    assert {change["kind"] for change in preview["preview"]["diff"]} == {"collection.create", "menu.upsert"}

    applied = await stack.call("apply_draft", {"draft_id": draft["id"]})
    assert applied["applied"] is True
    assert applied["result"]["collections"][0]["slug"] == slug

    schema = await stack.call("get_collection_schema", {"slug": slug})
    assert {field["key"] for field in schema["fields"]} >= {"title", "amount", "phone"}
    assert schema["schema_version"] == 1

    navigation = await stack.call("get_navigation")
    assert slug in {section["slug"] for section in navigation["sections"]}
    assert navigation["menu"], "пункт меню должен появиться из метаданных"

    collection_resource = await stack.session.read_resource(f"crm://collections/{slug}")
    assert json.loads(collection_resource.contents[0].text)["slug"] == slug

    first = await stack.call(
        "create_record",
        {"slug": slug, "data": {"title": "Сделка 1", "amount": 1500, "phone": "8 999 000 00 00"}},
    )
    await stack.call(
        "create_record",
        {"slug": slug, "data": {"title": "Сделка 2", "amount": 100}},
    )
    assert first["data"]["phone"] == "+79990000000"

    listed = await stack.call("list_records", {"slug": slug, "filters": ["amount:gte:1000"]})
    assert listed["total"] == 1
    assert listed["items"][0]["data"]["title"] == "Сделка 1"

    found = await stack.call("search_records", {"query": "сделка 1", "collections": [slug]})
    assert found["total"] == 1
    assert found["collections"][0]["items"][0]["id"] == first["id"]

    updated = await stack.call(
        "update_record",
        {"slug": slug, "record_id": first["id"], "data": {"amount": 2000}},
    )
    assert updated["data"]["amount"] == 2000
    assert updated["data"]["title"] == "Сделка 1"

    fetched = await stack.call("get_record", {"slug": slug, "record_id": first["id"]})
    assert fetched["data"]["amount"] == 2000

    deleted = await stack.call(
        "delete_record",
        {"slug": slug, "record_id": first["id"], "confirm": True},
    )
    assert deleted["deleted"] is True
    remaining = await stack.call("list_records", {"slug": slug})
    assert remaining["total"] == 1

    audit = await stack.call("get_audit_log", {"operation": "draft.apply", "limit": 5})
    assert audit["total"] >= 1
    assert audit["items"][0]["actor_type"] == "agent"


async def test_agent_edits_draft_before_apply(stack):
    draft = (
        await stack.call(
            "create_draft",
            {
                "operations": [
                    {"op": "create_collection", "slug": "deals", "name": "Сделки", "fields": []},
                ],
            },
        )
    )["draft"]
    assert draft["status"] == "pending"

    edited = await stack.call(
        "edit_draft",
        {
            "draft_id": draft["id"],
            "operations": [
                {
                    "op": "create_collection",
                    "slug": "deals",
                    "name": "Сделки",
                    "fields": [{"key": "title", "label": "Название", "type": "text", "required": True}],
                },
                {"op": "upsert_menu_item", "label": "Сделки", "collection": "deals"},
            ],
        },
    )
    assert edited["preview"]["classification"] == "additive"

    rejected = await stack.call("reject_draft", {"draft_id": draft["id"], "reason": "не нужно"})
    assert rejected["status"] == "rejected"
    listing = await stack.call("list_collections")
    assert listing["items"] == []
    assert listing["total"] == 0


async def test_agent_reads_catalog_and_project(stack):
    collection = (
        await stack.call(
            "create_draft",
            {
                "operations": [
                    {
                        "op": "create_collection",
                        "slug": "deals",
                        "name": "Сделки",
                        "fields": [{"key": "title", "label": "Название", "type": "text"}],
                    },
                ],
            },
        )
    )["draft"]
    await stack.call("apply_draft", {"draft_id": collection["id"]})

    catalog = await stack.call("get_catalog")
    assert catalog["catalog"]["collections"][0]["slug"] == "deals"
    markdown = await stack.call("get_catalog", {"markdown": True})
    assert "`deals`" in markdown["markdown"]

    versions = await stack.call("list_versions", {"slug": "deals"})
    assert versions["current_version"] == 1
    assert versions["items"][0]["version"] == 1
