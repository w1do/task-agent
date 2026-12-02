"""Schema versions and rollback through the draft pipeline."""

from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
)


def test_versions_are_snapshotted_and_rollback_restores_schema(client):
    make_collection(client, slug="deals", name="Сделки")
    assert insert_record(client, "deals", {"title": "Сделка"}).status_code == 201

    addition = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"}],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    assert collection_schema(client, "deals")["schema_version"] == 2

    versions = client.get("/api/collections/deals/versions", headers=agent_headers()).json()
    assert [item["version"] for item in versions["items"]] == [2, 1]
    assert versions["items"][0]["snapshot"]["schema_version"] == 2
    assert versions["items"][0]["actor_type"] == "agent"

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    draft = payload["draft"]
    assert draft["base_version"] == 2
    assert draft["note"] and "версии 1" in draft["note"]
    assert payload["preview"]["classification"] == "destructive"
    assert any(change["kind"] == "field.remove" for change in payload["preview"]["diff"])

    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    schema = collection_schema(client, "deals")
    assert schema["schema_version"] == 3
    assert [field["key"] for field in schema["fields"]] == ["title"]
    assert list_records(client, "deals")["total"] == 1

    versions = client.get("/api/collections/deals/versions", headers=agent_headers()).json()
    assert versions["current_version"] == 3
    assert [item["version"] for item in versions["items"]] == [3, 2, 1]


def test_additive_rollback_is_applied_without_confirmation(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
        ],
    )
    removal = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "amount"}])
    assert apply_draft(client, removal["id"], confirm=True).status_code == 200
    assert collection_schema(client, "deals")["schema_version"] == 2

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    draft = response.json()["draft"]
    assert response.json()["preview"]["classification"] == "additive"
    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert keys == ["title", "amount"]


def test_rollback_to_unknown_version_returns_404(client):
    make_collection(client, slug="deals", name="Сделки")
    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 42},
        headers=agent_headers(),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
