from __future__ import annotations

import time

from helpers import (
    apply_draft,
    audit_entries,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    preview_draft,
)


def _records_by_id(client, slug: str) -> dict[int, dict]:
    return {item["id"]: item for item in list_records(client, slug)["items"]}


def test_text_to_number_migrates_and_reports_non_convertible_ids(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "amount", "label": "Сумма", "type": "text"}],
    )
    first = insert_record(client, "deals", {"amount": "10"}).json()
    broken = insert_record(client, "deals", {"amount": "не число"}).json()
    third = insert_record(client, "deals", {"amount": "20.5"}).json()
    before = _records_by_id(client, "deals")

    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "number"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
    assert warning["records_with_values"] == 3
    assert warning["migration_available"] is True
    assert warning["values_reset"] is False
    assert warning["non_convertible_count"] == 1
    assert warning["non_convertible_ids"] == [broken["id"]]
    assert str(broken["id"]) in warning["message"]

    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    error = denied.json()["error"]
    assert error["code"] == "CONFIRMATION_REQUIRED"
    assert error["details"]["non_convertible"] == {
        "count": 1,
        "record_ids": [broken["id"]],
    }
    assert str(broken["id"]) in error["message"]
    assert _records_by_id(client, "deals")[broken["id"]]["data"]["amount"] == "не число"

    time.sleep(0.01)
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    after = _records_by_id(client, "deals")
    assert after[first["id"]]["data"]["amount"] == 10
    assert after[broken["id"]]["data"]["amount"] is None
    assert after[third["id"]]["data"]["amount"] == 20.5
    assert after[broken["id"]]["updated_at"] != before[broken["id"]]["updated_at"]
    assert after[first["id"]]["updated_at"] != before[first["id"]]["updated_at"]

    entries = audit_entries(client, operation="field.type_change")
    assert entries[0]["details"]["records_affected"] == 3
    assert entries[0]["details"]["migrated"] == 2
    assert entries[0]["details"]["values_reset"] == 1
    assert entries[0]["details"]["non_convertible_count"] == 1
    assert entries[0]["details"]["non_convertible_ids"] == [broken["id"]]


def test_missing_migration_handler_nulls_values_only_with_confirmation(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "payload", "label": "Данные", "type": "text"}],
    )
    first = insert_record(client, "deals", {"payload": "А"}).json()
    second = insert_record(client, "deals", {"payload": "Б"}).json()
    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "payload", "type": "requisites"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
    assert warning["migration_available"] is False
    assert warning["values_reset"] is True
    assert warning["non_convertible_count"] == 2
    assert sorted(warning["non_convertible_ids"]) == sorted([first["id"], second["id"]])

    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    error = denied.json()["error"]
    assert error["code"] == "CONFIRMATION_REQUIRED"
    assert error["details"]["non_convertible"]["count"] == 2
    assert _records_by_id(client, "deals")[first["id"]]["data"]["payload"] == "А"

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    after = _records_by_id(client, "deals")
    assert after[first["id"]]["data"]["payload"] is None
    assert after[second["id"]]["data"]["payload"] is None
    assert collection_schema(client, "deals")["fields"][0]["type"] == "requisites"
    entries = audit_entries(client, operation="field.type_change")
    assert entries[0]["details"]["migration_available"] is False
    assert entries[0]["details"]["values_reset"] == 2


def test_number_to_text_converts_values(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "amount", "label": "Сумма", "type": "number"}],
    )
    record = insert_record(client, "deals", {"amount": 100}).json()
    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "text"}],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
    assert warning["migration_available"] is True
    assert warning["non_convertible_count"] == 0
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    assert _records_by_id(client, "deals")[record["id"]]["data"]["amount"] == "100"


def test_text_to_status_uses_options_and_migrates(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "stage", "label": "Стадия", "type": "text"}],
    )
    good = insert_record(client, "deals", {"stage": "new"}).json()
    bad = insert_record(client, "deals", {"stage": "unknown"}).json()
    draft = create_draft(
        client,
        [
            {
                "op": "update_field",
                "slug": "deals",
                "key": "stage",
                "type": "status",
                "config": {
                    "options": [
                        {"value": "new", "label": "Новый"},
                        {"value": "won", "label": "Успешно"},
                    ],
                },
            },
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    warning = next(item for item in preview["warnings"] if item["code"] == "FIELD_TYPE_CHANGE")
    assert warning["non_convertible_count"] == 1
    assert warning["non_convertible_ids"] == [bad["id"]]
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    after = _records_by_id(client, "deals")
    assert after[good["id"]]["data"]["stage"] == "new"
    assert after[bad["id"]]["data"]["stage"] is None
