from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    audit_entries,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    navigation,
    preview_draft,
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


def test_rollback_restores_field_values_from_data_snapshot(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "comment", "label": "Комментарий", "type": "text"},
        ],
    )
    assert insert_record(
        client,
        "deals",
        {"title": "Сделка", "comment": "важное"},
    ).status_code == 201
    removal = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    assert apply_draft(client, removal["id"], confirm=True).status_code == 200
    assert "comment" not in list_records(client, "deals")["items"][0]["data"]

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    draft = payload["draft"]
    assert draft["rollback_version"] == 1
    assert payload["preview"]["classification"] == "additive"
    warning = next(
        item for item in payload["preview"]["warnings"] if item["code"] == "ROLLBACK_DATA_RESTORE"
    )
    assert warning["version"] == 1
    assert warning["records"] == 1

    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    schema = collection_schema(client, "deals")
    assert [field["key"] for field in schema["fields"]] == ["title", "comment"]
    records = list_records(client, "deals")["items"]
    assert records[0]["data"]["comment"] == "важное"
    entries = audit_entries(client, operation="collection.rollback_data")
    assert entries[0]["details"]["version"] == 1
    assert entries[0]["details"]["restored_records"] == 1


def test_rollback_after_type_change_restores_previous_format(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "amount", "label": "Сумма", "type": "text"}],
    )
    assert insert_record(client, "deals", {"amount": "1234.50"}).status_code == 201
    assert insert_record(client, "deals", {"amount": "не число"}).status_code == 201
    change = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "number"}],
    )
    assert apply_draft(client, change["id"], confirm=True).status_code == 200

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    draft = payload["draft"]
    assert payload["preview"]["classification"] == "destructive"
    assert any(
        item["code"] == "ROLLBACK_DATA_RESTORE" and item["version"] == 1
        for item in payload["preview"]["warnings"]
    )
    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    assert collection_schema(client, "deals")["fields"][0]["type"] == "text"
    values = sorted(
        (record["data"].get("amount") for record in list_records(client, "deals")["items"]),
        key=lambda value: (value is None, value),
    )
    assert values == ["1234.50", "не число"]


def test_rollback_without_snapshot_warns_that_data_is_not_restored(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
        ],
    )
    addition = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "phone",
                "label": "Телефон",
                "type": "phone",
            },
        ],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    assert insert_record(
        client,
        "deals",
        {"title": "Сделка", "amount": 50, "phone": "8 999 000 00 00"},
    ).status_code == 201

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    warning = next(
        item for item in payload["preview"]["warnings"] if item["code"] == "ROLLBACK_DATA_MISSING"
    )
    assert warning["version"] == 1
    assert "не будут восстановлены" in warning["message"]
    applied = apply_draft(client, payload["draft"]["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    record = list_records(client, "deals")["items"][0]
    assert "phone" not in record["data"]
    assert record["data"]["amount"] == 50


def test_rename_field_operation_is_additive_and_rollback_keeps_values(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "comment", "label": "Комментарий", "type": "text"},
        ],
    )
    assert insert_record(
        client,
        "deals",
        {"title": "Сделка", "comment": "важное"},
    ).status_code == 201

    draft = create_draft(
        client,
        [{"op": "rename_field", "slug": "deals", "key": "comment", "new_key": "note"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert [change["kind"] for change in preview["diff"]] == ["field.rename"]
    assert apply_draft(client, draft["id"]).status_code == 200

    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert keys == ["title", "note"]
    record = list_records(client, "deals")["items"][0]
    assert record["data"] == {"title": "Сделка", "note": "важное"}

    response = client.post(
        "/api/collections/deals/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    rollback = response.json()
    operation = rollback["draft"]["operations"][0]
    assert operation["op"] == "rename_field"
    assert operation["key"] == "note"
    assert operation["new_key"] == "comment"
    assert rollback["preview"]["classification"] == "additive"
    applied = apply_draft(client, rollback["draft"]["id"])
    assert applied.status_code == 200, applied.text

    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert keys == ["title", "comment"]
    record = list_records(client, "deals")["items"][0]
    assert record["data"] == {"title": "Сделка", "comment": "важное"}


def test_rename_collection_updates_menu_permissions_and_rollback(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    assert insert_record(client, "deals", {"title": "Сделка"}).status_code == 201
    client.post(
        "/api/users",
        json={"email": "sales@example.com", "password": "sales-pass"},
        headers=admin_headers,
    )
    grant = create_draft(
        client,
        [
            {
                "op": "set_permission",
                "slug": "deals",
                "user_email": "sales@example.com",
                "can_read": True,
            },
        ],
    )
    assert apply_draft(client, grant["id"]).status_code == 200

    draft = create_draft(
        client,
        [{"op": "rename_collection", "slug": "deals", "new_slug": "sales"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert any(change["kind"] == "collection.rename" for change in preview["diff"])
    assert apply_draft(client, draft["id"]).status_code == 200

    assert client.get("/api/collections/deals", headers=agent_headers()).status_code == 404
    schema = collection_schema(client, "sales")
    assert schema["slug"] == "sales"
    assert schema["schema_version"] == 2
    assert list_records(client, "sales")["total"] == 1

    payload = navigation(client)
    assert [section["slug"] for section in payload["sections"]] == ["sales"]
    assert payload["menu"][0]["collection_slug"] == "sales"
    from helpers import login

    user_headers = login(client, "sales@example.com", "sales-pass")
    assert [section["slug"] for section in navigation(client, headers=user_headers)["sections"]] == [
        "sales",
    ]

    response = client.post(
        "/api/collections/sales/rollback",
        json={"version": 1},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    rollback = response.json()
    assert rollback["draft"]["operations"][0] == {
        "op": "rename_collection",
        "slug": "sales",
        "new_slug": "deals",
    }
    applied = apply_draft(client, rollback["draft"]["id"])
    assert applied.status_code == 200, applied.text

    assert collection_schema(client, "deals")["slug"] == "deals"
    assert list_records(client, "deals")["items"][0]["data"] == {"title": "Сделка"}
    assert navigation(client)["menu"][0]["collection_slug"] == "deals"
    assert [section["slug"] for section in navigation(client, headers=user_headers)["sections"]] == [
        "deals",
    ]


def test_rename_aliases_follow_dotted_kinds(client):
    make_collection(client, slug="deals", name="Сделки")
    field_draft = create_draft(
        client,
        [{"op": "field.rename", "slug": "deals", "key": "title", "new_key": "name"}],
    )
    assert field_draft["operations"][0]["op"] == "rename_field"
    assert apply_draft(client, field_draft["id"]).status_code == 200
    collection_draft = create_draft(
        client,
        [{"op": "collection.rename", "slug": "deals", "new_slug": "sales"}],
    )
    assert collection_draft["operations"][0]["op"] == "rename_collection"
    assert apply_draft(client, collection_draft["id"]).status_code == 200
    assert collection_schema(client, "sales")["fields"][0]["key"] == "name"
