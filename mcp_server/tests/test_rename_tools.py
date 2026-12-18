from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


async def test_rename_field_and_collection_tools_preserve_values(stack):
    created = await stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {"key": "comment", "label": "Комментарий", "type": "text"},
            ],
        },
    )
    await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})
    record = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка", "comment": "важное"}},
    )

    renamed_field = await stack.call(
        "rename_field",
        {"slug": "deals", "key": "comment", "new_key": "note"},
    )
    assert renamed_field["preview"]["classification"] == "additive"
    assert [change["kind"] for change in renamed_field["preview"]["diff"]] == ["field.rename"]
    await stack.call("apply_draft", {"draft_id": renamed_field["draft"]["id"]})
    fetched = await stack.call(
        "get_record",
        {"slug": "deals", "record_id": record["id"]},
    )
    assert fetched["data"] == {"title": "Сделка", "note": "важное"}

    via_update = await stack.call(
        "update_field",
        {"slug": "deals", "key": "note", "new_key": "memo"},
    )
    assert via_update["draft"]["operations"][0]["op"] == "rename_field"
    await stack.call("apply_draft", {"draft_id": via_update["draft"]["id"]})

    renamed_collection = await stack.call(
        "rename_collection",
        {"slug": "deals", "new_slug": "sales"},
    )
    assert renamed_collection["preview"]["classification"] == "additive"
    assert any(
        change["kind"] == "collection.rename"
        for change in renamed_collection["preview"]["diff"]
    )
    await stack.call("apply_draft", {"draft_id": renamed_collection["draft"]["id"]})

    schema = await stack.call("get_collection_schema", {"slug": "sales"})
    assert schema["slug"] == "sales"
    navigation = await stack.call("get_navigation")
    assert [section["slug"] for section in navigation["sections"]] == ["sales"]
    fetched = await stack.call(
        "get_record",
        {"slug": "sales", "record_id": record["id"]},
    )
    assert fetched["data"] == {"title": "Сделка", "memo": "важное"}

    data_model = await stack.session.read_resource("crm://data-model")
    text = data_model.contents[0].text
    assert "rename_collection" in text
    assert "rename_field" in text


async def test_update_collection_supports_new_slug(stack):
    created = await stack.call(
        "create_collection",
        {
            "slug": "notes",
            "name": "Заметки",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    )
    await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})
    renamed = await stack.call(
        "update_collection",
        {"slug": "notes", "new_slug": "memo", "name": "Памятки"},
    )
    assert any(
        operation["op"] == "rename_collection"
        for operation in renamed["draft"]["operations"]
    )
    await stack.call("apply_draft", {"draft_id": renamed["draft"]["id"]})
    schema = await stack.call("get_collection_schema", {"slug": "memo"})
    assert schema["name"] == "Памятки"
