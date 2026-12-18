from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    audit_entries,
    create_draft,
    insert_record,
    list_records,
    make_collection,
)


def _deals_schema(client) -> None:
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
        ],
    )


def test_record_versions_track_create_update_delete_restore_and_rollback(client) -> None:
    _deals_schema(client)
    created = insert_record(
        client,
        "deals",
        {"title": "Старая", "amount": 10},
    ).json()
    record_id = created["id"]
    versions_url = f"/api/collections/deals/records/{record_id}/versions"
    initial = client.get(versions_url, headers=agent_headers())
    assert initial.status_code == 200, initial.text
    payload = initial.json()
    assert payload["current_version"] == 1
    assert payload["total"] == 1
    first = payload["items"][0]
    assert first["version"] == 1
    assert first["operation"] == "create"
    assert first["before"] is None
    assert first["after"] == {"title": "Старая", "amount": 10}
    assert first["actor_type"] == "agent"
    assert first["actor_id"] == "agent"
    assert first["created_at"]

    patched = client.patch(
        f"/api/collections/deals/records/{record_id}",
        json={"title": "Новая", "amount": 20},
        headers=agent_headers(),
    )
    assert patched.status_code == 200
    second = client.get(versions_url, headers=agent_headers()).json()["items"][0]
    assert second["version"] == 2
    assert second["operation"] == "update"
    assert second["before"] == {"title": "Старая", "amount": 10}
    assert second["after"] == {"title": "Новая", "amount": 20}

    record_url = f"/api/collections/deals/records/{record_id}"
    assert client.delete(record_url, headers=agent_headers()).status_code == 204
    deleted_payload = client.get(versions_url, headers=agent_headers()).json()
    assert deleted_payload["items"][0]["operation"] == "delete"
    restored = client.post(f"{record_url}/restore", headers=agent_headers())
    assert restored.status_code == 200
    restored_payload = client.get(versions_url, headers=agent_headers()).json()
    assert restored_payload["items"][0]["operation"] == "restore"
    assert restored_payload["current_version"] == 4

    denied = client.post(
        f"{versions_url}/1/rollback",
        headers=agent_headers(),
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert list_records(client, "deals")["items"][0]["data"] == {
        "title": "Новая",
        "amount": 20,
    }

    rolled_back = client.post(
        f"{versions_url}/1/rollback",
        params={"confirm": "true"},
        headers=agent_headers(),
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["data"] == {"title": "Старая", "amount": 10}
    after_rollback = client.get(versions_url, headers=agent_headers()).json()
    assert after_rollback["current_version"] == 5
    latest = after_rollback["items"][0]
    assert latest["version"] == 5
    assert latest["operation"] == "rollback"
    assert latest["before"] == {"title": "Новая", "amount": 20}
    assert latest["after"] == {"title": "Старая", "amount": 10}
    entries = audit_entries(client, operation="record.rollback")
    assert entries
    assert entries[0]["target"] == f"collection:deals:record:{record_id}"
    assert entries[0]["details"]["before"] == {"title": "Новая", "amount": 20}
    assert entries[0]["details"]["after"] == {"title": "Старая", "amount": 10}
    assert entries[0]["details"]["version"] == 1


def test_record_rollback_validates_current_schema(client) -> None:
    make_collection(
        client,
        slug="notes",
        name="Заметки",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    created = insert_record(client, "notes", {"title": "Заметка"}).json()
    addition = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "notes",
                "key": "body",
                "label": "Текст",
                "type": "text",
                "required": True,
            },
        ],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    response = client.post(
        f"/api/collections/notes/records/{created['id']}/versions/1/rollback",
        params={"confirm": "true"},
        headers=agent_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "body" in response.json()["error"]["details"]["fields"]
    fetched = client.get(
        f"/api/collections/notes/records/{created['id']}",
        headers=agent_headers(),
    ).json()
    assert fetched["data"] == {"title": "Заметка"}


def test_record_version_errors_return_not_found(client) -> None:
    _deals_schema(client)
    created = insert_record(client, "deals", {"title": "Сделка"}).json()
    missing_version = client.post(
        f"/api/collections/deals/records/{created['id']}/versions/99/rollback",
        params={"confirm": "true"},
        headers=agent_headers(),
    )
    assert missing_version.status_code == 404
    assert missing_version.json()["error"]["code"] == "NOT_FOUND"
    missing_record = client.get(
        "/api/collections/deals/records/999/versions",
        headers=agent_headers(),
    )
    assert missing_record.status_code == 404
    assert missing_record.json()["error"]["code"] == "NOT_FOUND"
