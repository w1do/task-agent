from __future__ import annotations

import json

from helpers import (
    audit_entries,
    insert_record,
    list_records,
    login,
    make_collection,
)


def _setup(client, admin_headers):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
        ],
    )
    user = client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "manager-pass"},
        headers=admin_headers,
    ).json()
    grant = client.put(
        f"/api/users/{user['id']}/permissions",
        json={
            "collection": "deals",
            "can_read": True,
            "can_write": True,
            "field_read_deny": ["amount"],
            "field_write_deny": ["amount"],
            "row_rules": [{"field": "owner", "op": "eq", "value": "{{user.email}}"}],
        },
        headers=admin_headers,
    )
    assert grant.status_code == 200, grant.text
    return user, login(client, "manager@example.com", "manager-pass")


def test_row_level_and_hidden_fields_on_list_get_filter_sort_aggregate(client, admin_headers):
    user, manager_headers = _setup(client, admin_headers)
    own = insert_record(client, "deals", {"title": "Моя сделка"}, headers=manager_headers)
    assert own.status_code == 201, own.text
    own_id = own.json()["id"]
    foreign = insert_record(client, "deals", {"title": "Чужая", "amount": 500}, headers=admin_headers)
    assert foreign.status_code == 201
    foreign_id = foreign.json()["id"]
    updated = client.patch(
        f"/api/collections/deals/records/{own_id}",
        json={"amount": 100},
        headers=admin_headers,
    )
    assert updated.status_code == 200

    listing = list_records(client, "deals", headers=manager_headers)
    assert listing["total"] == 1
    assert [item["id"] for item in listing["items"]] == [own_id]
    assert listing["items"][0]["data"] == {"title": "Моя сделка"}

    own_get = client.get(f"/api/collections/deals/records/{own_id}", headers=manager_headers)
    assert own_get.status_code == 200
    assert "amount" not in own_get.json()["data"]

    foreign_get = client.get(f"/api/collections/deals/records/{foreign_id}", headers=manager_headers)
    assert foreign_get.status_code == 403
    assert foreign_get.json()["error"]["code"] == "FORBIDDEN"

    schema = client.get("/api/collections/deals", headers=manager_headers).json()
    assert [field["key"] for field in schema["fields"]] == ["title"]

    bad_filter = client.get(
        "/api/collections/deals/records",
        params={"filter": "amount:gte:50"},
        headers=manager_headers,
    )
    assert bad_filter.status_code == 422
    assert bad_filter.json()["error"]["details"]["code"] == "field_forbidden"
    bad_sort = client.get(
        "/api/collections/deals/records",
        params={"sort": "-amount"},
        headers=manager_headers,
    )
    assert bad_sort.status_code == 422
    bad_metric = client.get(
        "/api/collections/deals/aggregate",
        params={"metric": "sum:amount"},
        headers=manager_headers,
    )
    assert bad_metric.status_code == 422
    aggregate = client.get(
        "/api/collections/deals/aggregate",
        params={"metric": "count"},
        headers=manager_headers,
    )
    assert aggregate.status_code == 200
    assert aggregate.json()["metrics"]["count"] == 1

    write_hidden = client.patch(
        f"/api/collections/deals/records/{own_id}",
        json={"amount": 999},
        headers=manager_headers,
    )
    assert write_hidden.status_code == 403
    assert write_hidden.json()["error"]["code"] == "FORBIDDEN"

    create_hidden = insert_record(
        client,
        "deals",
        {"title": "Новая", "amount": 10},
        headers=manager_headers,
    )
    assert create_hidden.status_code == 403

    delete_foreign = client.delete(
        f"/api/collections/deals/records/{foreign_id}",
        headers=manager_headers,
    )
    assert delete_foreign.status_code == 403

    updated_title = client.patch(
        f"/api/collections/deals/records/{own_id}",
        json={"title": "Моя обновлённая"},
        headers=manager_headers,
    )
    assert updated_title.status_code == 200
    assert updated_title.json()["data"] == {"title": "Моя обновлённая"}

    versions = client.get(
        f"/api/collections/deals/records/{own_id}/versions",
        headers=manager_headers,
    )
    assert versions.status_code == 200
    for item in versions.json()["items"]:
        assert "amount" not in (item["before"] or {})
        assert "amount" not in (item["after"] or {})

    entries = audit_entries(
        client,
        headers=admin_headers,
        operation="record.update",
        actor_id="manager@example.com",
    )
    assert entries
    for entry in entries:
        text = json.dumps(entry["details"], ensure_ascii=False)
        assert "amount" not in text

    delete_own = client.delete(
        f"/api/collections/deals/records/{own_id}",
        headers=manager_headers,
    )
    assert delete_own.status_code == 204
    assert user["id"] > 0


def test_read_allow_list_and_roles_merge_and_crud(client, admin_headers):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "amount", "label": "Сумма", "type": "number"},
            {"key": "note", "label": "Заметка", "type": "text"},
        ],
    )
    record = insert_record(
        client,
        "deals",
        {"title": "Сделка", "amount": 10, "note": "секрет"},
        headers=admin_headers,
    )
    assert record.status_code == 201
    user = client.post(
        "/api/users",
        json={"email": "viewer@example.com", "password": "viewer-pass"},
        headers=admin_headers,
    ).json()

    role = client.post(
        "/api/roles",
        json={
            "name": "Продавец",
            "description": "Читает сумму",
            "permissions": [
                {
                    "collection": "deals",
                    "can_read": True,
                    "can_write": False,
                    "field_read_allow": ["title", "amount"],
                },
            ],
        },
        headers=admin_headers,
    )
    assert role.status_code == 201, role.text
    role_id = role.json()["id"]
    assigned = client.put(
        f"/api/users/{user['id']}/roles",
        json={"role_ids": [role_id]},
        headers=admin_headers,
    )
    assert assigned.status_code == 200
    assert [item["name"] for item in assigned.json()["roles"]] == ["Продавец"]

    viewer_headers = login(client, "viewer@example.com", "viewer-pass")
    listed = list_records(client, "deals", headers=viewer_headers)
    assert listed["items"][0]["data"] == {"title": "Сделка", "amount": 10}
    forbidden = insert_record(
        client,
        "deals",
        {"title": "Нельзя"},
        headers=viewer_headers,
    )
    assert forbidden.status_code == 403

    roles = client.get("/api/roles", headers=admin_headers).json()
    assert any(item["id"] == role_id and item["name"] == "Продавец" for item in roles["items"])
    updated = client.put(
        f"/api/roles/{role_id}",
        json={
            "name": "Продавец",
            "description": "Пишет",
            "permissions": [{"collection": "deals", "can_read": True, "can_write": True}],
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200
    writable = insert_record(
        client,
        "deals",
        {"title": "Теперь можно"},
        headers=viewer_headers,
    )
    assert writable.status_code == 201

    deleted = client.delete(f"/api/roles/{role_id}", headers=admin_headers)
    assert deleted.status_code == 204
    after_delete = client.get("/api/collections/deals/records", headers=viewer_headers)
    assert after_delete.status_code == 403


def test_direct_permission_and_role_combine_and_preserve_fields_on_update(client, admin_headers):
    _setup(client, admin_headers)
    users = client.get("/api/users", headers=admin_headers).json()["items"]
    manager = next(item for item in users if item["email"] == "manager@example.com")
    permission = manager["permissions"][0]
    assert permission["field_read_deny"] == ["amount"]
    assert permission["row_rules"][0]["field"] == "owner"
    assert "field_read_allow" in permission
