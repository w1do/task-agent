"""Recreating a collection inside one draft replaces the previous row."""

from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    collection_schema,
    create_draft,
    make_collection,
    navigation,
    preview_draft,
)


def test_delete_and_recreate_collection_in_one_draft(client):
    make_collection(client, slug="deals", name="Сделки")
    draft = create_draft(
        client,
        [
            {"op": "delete_collection", "slug": "deals"},
            {
                "op": "create_collection",
                "slug": "deals",
                "name": "Сделки (новая)",
                "fields": [{"key": "title", "label": "Название", "type": "text"}],
            },
            {"op": "upsert_menu_item", "label": "Сделки", "collection": "deals"},
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "destructive"
    assert [change["kind"] for change in preview["diff"]].count("collection.delete") == 1
    assert any(change["kind"] == "collection.create" for change in preview["diff"])

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    schema = collection_schema(client, "deals")
    assert schema["name"] == "Сделки (новая)"
    assert schema["schema_version"] == 1
    assert [section["slug"] for section in navigation(client)["sections"]] == ["deals"]

    versions = client.get("/api/collections/deals/versions", headers=agent_headers()).json()
    assert versions["current_version"] == 1
