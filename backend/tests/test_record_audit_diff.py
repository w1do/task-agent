from __future__ import annotations

import json

from helpers import (
    agent_headers,
    audit_entries,
    insert_record,
    make_collection,
)


def _secrets_schema(client) -> None:
    make_collection(
        client,
        slug="accounts",
        name="Аккаунты",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "password", "label": "Пароль", "type": "text"},
            {"key": "api_token", "label": "Токен", "type": "text"},
            {"key": "secret_note", "label": "Заметка", "type": "text"},
        ],
    )


def test_record_create_and_update_audit_store_masked_diff(client) -> None:
    _secrets_schema(client)
    created = insert_record(
        client,
        "accounts",
        {
            "title": "Основной",
            "password": "super-secret",
            "api_token": "token-123",
            "secret_note": "скрыто",
        },
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    create_entries = audit_entries(client, operation="record.create")
    assert create_entries
    create_details = create_entries[0]["details"]
    assert create_entries[0]["target"] == f"collection:accounts:record:{record_id}"
    assert create_details["before"] == {}
    assert create_details["after"]["title"] == "Основной"
    assert create_details["after"]["password"] == "***"
    assert create_details["after"]["api_token"] == "***"
    assert create_details["after"]["secret_note"] == "***"
    assert "super-secret" not in json.dumps(create_entries, ensure_ascii=False)

    updated = client.patch(
        f"/api/collections/accounts/records/{record_id}",
        json={"title": "Изменённый"},
        headers=agent_headers(),
    )
    assert updated.status_code == 200
    update_entries = audit_entries(client, operation="record.update")
    assert update_entries
    details = update_entries[0]["details"]
    assert details["before"] == {"title": "Основной"}
    assert details["after"] == {"title": "Изменённый"}

    password_changed = client.patch(
        f"/api/collections/accounts/records/{record_id}",
        json={"password": "new-super-secret"},
        headers=agent_headers(),
    )
    assert password_changed.status_code == 200
    password_entries = audit_entries(client, operation="record.update")
    password_details = password_entries[0]["details"]
    assert password_details["before"] == {"password": "***"}
    assert password_details["after"] == {"password": "***"}
    assert "new-super-secret" not in json.dumps(password_entries, ensure_ascii=False)


def test_delete_and_restore_audit_store_before_after(client) -> None:
    _secrets_schema(client)
    created = insert_record(
        client,
        "accounts",
        {"title": "Аккаунт", "password": "hidden"},
    ).json()
    url = f"/api/collections/accounts/records/{created['id']}"
    assert client.delete(url, headers=agent_headers()).status_code == 204
    delete_entries = audit_entries(client, operation="record.delete")
    assert delete_entries
    delete_details = delete_entries[0]["details"]
    assert delete_details["before"]["title"] == "Аккаунт"
    assert delete_details["before"]["password"] == "***"
    assert delete_details["after"] == {}
    assert "hidden" not in json.dumps(delete_entries, ensure_ascii=False)

    assert client.post(f"{url}/restore", headers=agent_headers()).status_code == 200
    restore_entries = audit_entries(client, operation="record.restore")
    assert restore_entries
    restore_details = restore_entries[0]["details"]
    assert restore_details["before"] == {}
    assert restore_details["after"]["title"] == "Аккаунт"
    assert restore_details["after"]["password"] == "***"
