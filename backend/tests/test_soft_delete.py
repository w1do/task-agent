from __future__ import annotations

from helpers import (
    agent_headers,
    audit_entries,
    insert_record,
    list_records,
    login,
    make_collection,
)


def _simple_schema(client) -> None:
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {
                "key": "email",
                "label": "Email",
                "type": "text",
                "config": {"unique": True},
            },
        ],
    )


def test_soft_delete_hides_record_moves_to_trash_and_restores(client) -> None:
    _simple_schema(client)
    created = insert_record(
        client,
        "deals",
        {"title": "Сделка", "email": "deal@example.com"},
    ).json()
    url = f"/api/collections/deals/records/{created['id']}"
    assert client.delete(url, headers=agent_headers()).status_code == 204
    assert list_records(client, "deals")["total"] == 0
    assert client.get(url, headers=agent_headers()).status_code == 404
    trash = list_records(client, "deals", params={"trash": "true"})
    assert trash["total"] == 1
    trashed = trash["items"][0]
    assert trashed["id"] == created["id"]
    assert trashed["deleted_at"] is not None
    assert trashed["deleted_by"] == "agent"
    entries = audit_entries(client, operation="record.delete")
    assert entries
    assert entries[0]["target"] == f"collection:deals:record:{created['id']}"
    assert entries[0]["details"]["before"] == {
        "title": "Сделка",
        "email": "deal@example.com",
    }

    restored = client.post(f"{url}/restore", headers=agent_headers())
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    assert list_records(client, "deals")["total"] == 1
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 0
    restore_entries = audit_entries(client, operation="record.restore")
    assert restore_entries
    assert restore_entries[0]["target"] == f"collection:deals:record:{created['id']}"


def test_deleted_record_does_not_block_unique_value(client) -> None:
    _simple_schema(client)
    first = insert_record(
        client,
        "deals",
        {"title": "Первая", "email": "same@example.com"},
    ).json()
    first_url = f"/api/collections/deals/records/{first['id']}"
    assert client.delete(first_url, headers=agent_headers()).status_code == 204
    second = insert_record(
        client,
        "deals",
        {"title": "Вторая", "email": "same@example.com"},
    )
    assert second.status_code == 201, second.text
    conflict = client.post(f"{first_url}/restore", headers=agent_headers())
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "VALIDATION_ERROR"
    assert conflict.json()["error"]["details"]["code"] == "unique_violation"
    assert conflict.json()["error"]["details"]["fields"]["email"] == "значение уже используется"
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 1

    second_url = f"/api/collections/deals/records/{second.json()['id']}"
    assert client.delete(second_url, headers=agent_headers()).status_code == 204
    purged = client.delete(
        f"{second_url}/purge",
        params={"confirm": "true"},
        headers=agent_headers(),
    )
    assert purged.status_code == 204
    restored = client.post(f"{first_url}/restore", headers=agent_headers())
    assert restored.status_code == 200, restored.text


def test_restore_checks_reference_targets(client) -> None:
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": "restrict"},
            },
        ],
    )
    company = insert_record(client, "companies", {"title": "Компания"}).json()
    deal = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"]},
    ).json()
    assert client.delete(
        f"/api/collections/deals/records/{deal['id']}",
        headers=agent_headers(),
    ).status_code == 204
    assert client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    ).status_code == 204
    blocked = client.post(
        f"/api/collections/deals/records/{deal['id']}/restore",
        headers=agent_headers(),
    )
    assert blocked.status_code == 422
    assert "удалена" in blocked.json()["error"]["details"]["fields"]["company"]
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 1
    assert client.post(
        f"/api/collections/companies/records/{company['id']}/restore",
        headers=agent_headers(),
    ).status_code == 200
    assert client.post(
        f"/api/collections/deals/records/{deal['id']}/restore",
        headers=agent_headers(),
    ).status_code == 200


def test_purge_requires_confirm_trash_and_manage_permission(client, admin_headers) -> None:
    _simple_schema(client)
    created = insert_record(
        client,
        "deals",
        {"title": "Сделка", "email": "purge@example.com"},
    ).json()
    url = f"/api/collections/deals/records/{created['id']}"
    active = client.delete(
        f"{url}/purge",
        params={"confirm": "true"},
        headers=agent_headers(),
    )
    assert active.status_code == 422
    assert active.json()["error"]["details"]["code"] == "not_in_trash"
    assert client.delete(url, headers=agent_headers()).status_code == 204

    unconfirmed = client.delete(f"{url}/purge", headers=agent_headers())
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 1

    reader = client.post(
        "/api/users",
        json={"email": "reader@example.com", "password": "reader-pass"},
        headers=admin_headers,
    ).json()
    writer = client.post(
        "/api/users",
        json={"email": "writer@example.com", "password": "writer-pass"},
        headers=admin_headers,
    ).json()
    for user, can_write in ((reader, False), (writer, True)):
        response = client.put(
            f"/api/users/{user['id']}/permissions",
            json={"collection": "deals", "can_read": True, "can_write": can_write},
            headers=admin_headers,
        )
        assert response.status_code == 200
    reader_headers = login(client, "reader@example.com", "reader-pass")
    denied = client.delete(
        f"{url}/purge",
        params={"confirm": "true"},
        headers=reader_headers,
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    writer_headers = login(client, "writer@example.com", "writer-pass")
    purged = client.delete(
        f"{url}/purge",
        params={"confirm": "true"},
        headers=writer_headers,
    )
    assert purged.status_code == 204
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 0
    assert client.get(url, headers=agent_headers()).status_code == 404
    entries = audit_entries(client, operation="record.purge")
    assert entries
    assert entries[0]["actor_id"] == "writer@example.com"
