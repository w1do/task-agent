from __future__ import annotations

import json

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

BASE_FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {"key": "amount", "label": "Сумма", "type": "number"},
    {"key": "comment", "label": "Комментарий", "type": "text"},
]


def _filled_collection(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=BASE_FIELDS)
    assert insert_record(
        client,
        "deals",
        {"title": "Сделка А", "amount": 100, "comment": "важное"},
    ).status_code == 201
    assert insert_record(client, "deals", {"title": "Сделка Б"}).status_code == 201


def test_adding_field_to_filled_collection_keeps_data(client):
    _filled_collection(client)
    draft = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "phone",
                "label": "Телефон",
                "type": "phone",
                "config": {"default_country_code": "7"},
            },
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert [change["kind"] for change in preview["diff"]] == ["field.add"]

    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    listing = list_records(client, "deals")
    assert listing["total"] == 2
    assert [record["data"]["title"] for record in listing["items"]] == ["Сделка А", "Сделка Б"]
    assert listing["items"][0]["data"]["comment"] == "важное"
    schema = collection_schema(client, "deals")
    assert schema["schema_version"] == 2
    assert [field["key"] for field in schema["fields"]] == ["title", "amount", "comment", "phone"]


def test_removing_field_with_data_requires_confirmation(client):
    _filled_collection(client)
    draft = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "destructive"
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_DATA_LOSS")
    assert warning["records_with_values"] == 1

    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    error = denied.json()["error"]
    assert error["code"] == "CONFIRMATION_REQUIRED"
    assert error["details"]["warnings"][0]["records_with_values"] == 1
    stored = client.get(f"/api/drafts/{draft['id']}", headers=agent_headers()).json()
    assert stored["status"] == "pending"
    assert "comment" in [field["key"] for field in collection_schema(client, "deals")["fields"]]

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    assert "comment" not in [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert list_records(client, "deals")["total"] == 2


def test_type_change_migrates_values_via_module(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "amount", "label": "Сумма", "type": "text"}],
    )
    insert_record(client, "deals", {"amount": "1234.50"})
    insert_record(client, "deals", {"amount": "не число"})

    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "number"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
    assert warning["records_with_values"] == 2
    assert warning["migration_available"] is True
    assert warning["values_reset"] is False

    assert apply_draft(client, draft["id"]).status_code == 409
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    values = sorted(
        (record["data"].get("amount") for record in list_records(client, "deals")["items"]),
        key=lambda value: (value is None, value),
    )
    assert values == [1234.5, None]
    assert list_records(client, "deals", params={"filter": "amount:gte:1000"})["total"] == 1


def test_name_conflict_keeps_the_draft(client):
    make_collection(client, slug="deals", name="Сделки")
    draft = create_draft(client, [{"op": "create_collection", "slug": "deals", "name": "Дубликат"}])
    response = apply_draft(client, draft["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NAME_CONFLICT"
    assert client.get(f"/api/drafts/{draft['id']}", headers=agent_headers()).json()["status"] == "pending"
    assert collection_schema(client, "deals")["name"] == "Сделки"


def test_invalid_raw_json_saves_invalid_draft_without_creating_a_section(client):
    response = client.post("/api/drafts", json={"raw": "{not a json"}, headers=agent_headers())
    assert response.status_code == 201
    draft = response.json()
    assert draft["status"] == "invalid"
    assert draft["errors"][0]["code"] == "INVALID_JSON"
    assert navigation(client)["sections"] == []

    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 422
    assert applied.json()["error"]["code"] == "VALIDATION_ERROR"


def test_raw_json_operations_are_applied(client):
    raw = json.dumps(
        {
            "operations": [
                {
                    "op": "create_collection",
                    "slug": "notes",
                    "name": "Заметки",
                    "fields": [{"key": "text", "label": "Текст", "type": "text"}],
                },
                {"op": "upsert_menu_item", "label": "Заметки", "collection": "notes"},
            ],
        },
        ensure_ascii=False,
    )
    draft = create_draft(client, raw=raw)
    assert draft["status"] == "pending"
    assert apply_draft(client, draft["id"]).status_code == 200
    assert [section["slug"] for section in navigation(client)["sections"]] == ["notes"]


def test_manual_patch_changes_the_draft(client):
    make_collection(client, slug="deals", name="Сделки")
    draft = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "first", "label": "Первое", "type": "text"}],
    )
    patched = client.patch(
        f"/api/drafts/{draft['id']}",
        json={
            "operations": [
                {
                    "op": "add_field",
                    "slug": "deals",
                    "key": "second",
                    "label": "Второе",
                    "type": "number",
                },
            ],
            "note": "ручная правка",
        },
        headers=agent_headers(),
    )
    assert patched.status_code == 200
    assert patched.json()["operations"][0]["key"] == "second"

    assert apply_draft(client, draft["id"]).status_code == 200
    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert "second" in keys
    assert "first" not in keys


def test_rejected_draft_cannot_be_applied(client):
    draft = create_draft(
        client,
        [{"op": "create_collection", "slug": "notes", "name": "Заметки"}],
    )
    response = client.post(
        f"/api/drafts/{draft['id']}/reject",
        json={"reason": "не нужно"},
        headers=agent_headers(),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 409
    assert applied.json()["error"]["code"] == "DRAFT_STATE_CONFLICT"
    assert navigation(client)["sections"] == []


def test_record_update_after_field_removal_still_works(client):
    _filled_collection(client)
    draft = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    assert apply_draft(client, draft["id"], confirm=True).status_code == 200
    record_id = list_records(client, "deals")["items"][0]["id"]
    response = client.patch(
        f"/api/collections/deals/records/{record_id}",
        json={"amount": 555},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"title": "Сделка А", "amount": 555}


def test_removing_field_deletes_values_and_writes_audit(client):
    _filled_collection(client)
    draft = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_DATA_LOSS")
    assert warning["records_with_values"] == 1
    assert "ключ исчезнет из записей" in warning["message"]

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    records = list_records(client, "deals")["items"]
    assert all("comment" not in record["data"] for record in records)
    entries = audit_entries(client, operation="field.remove")
    assert entries[0]["details"]["records_affected"] == 1
    assert entries[0]["details"]["records_with_values"] == 1


def test_renaming_field_moves_values_and_does_not_require_confirmation(client):
    _filled_collection(client)
    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "comment", "new_key": "note"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert [change["kind"] for change in preview["diff"]] == ["field.rename"]
    assert apply_draft(client, draft["id"]).status_code == 200

    listing = list_records(client, "deals")
    first = next(record for record in listing["items"] if record["data"]["title"] == "Сделка А")
    assert first["data"]["note"] == "важное"
    assert "comment" not in first["data"]


def test_permissions_can_be_granted_through_a_draft(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    client.post(
        "/api/users",
        json={"email": "sales@example.com", "password": "sales-pass"},
        headers=admin_headers,
    )
    draft = create_draft(
        client,
        [
            {
                "op": "set_permission",
                "slug": "deals",
                "user_email": "sales@example.com",
                "can_read": True,
                "can_write": False,
            },
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert apply_draft(client, draft["id"]).status_code == 200

    from helpers import login, navigation

    headers = login(client, "sales@example.com", "sales-pass")
    assert [section["slug"] for section in navigation(client, headers=headers)["sections"]] == [
        "deals",
    ]


def test_draft_payload_accepts_auto_and_overrides_setting(client):
    operations = [
        {
            "op": "create_collection",
            "slug": "notes",
            "name": "Заметки",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    ]
    forced = create_draft(client, operations, auto=True)
    assert forced["status"] == "applied"
    assert forced["result"]["collections"][0]["slug"] == "notes"

    second_operations = [
        {
            "op": "create_collection",
            "slug": "tasks",
            "name": "Задачи",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    ]
    manual = create_draft(client, second_operations, auto=False)
    assert manual["status"] == "pending"
    assert apply_draft(client, manual["id"]).status_code == 200


def test_update_collection_with_description_null_clears_description(client):
    make_collection(client, slug="deals", name="Сделки")
    update = create_draft(
        client,
        [
            {
                "op": "update_collection",
                "slug": "deals",
                "description": "Новое описание",
                "name": "Сделки 2",
            },
        ],
    )
    assert apply_draft(client, update["id"]).status_code == 200
    assert collection_schema(client, "deals")["description"] == "Новое описание"

    clear = create_draft(
        client,
        [{"op": "update_collection", "slug": "deals", "description": None}],
    )
    preview = preview_draft(client, clear["id"])["preview"]
    assert preview["classification"] == "additive"
    assert apply_draft(client, clear["id"]).status_code == 200
    schema = collection_schema(client, "deals")
    assert schema["description"] is None
    assert schema["name"] == "Сделки 2"
