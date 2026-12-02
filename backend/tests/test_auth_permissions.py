"""Agent key authentication, JWT login and per-collection permissions."""

from __future__ import annotations

from helpers import (
    agent_headers,
    audit_entries,
    insert_record,
    login,
    make_collection,
    navigation,
)


def test_wrong_agent_key_returns_401_and_changes_nothing(client):
    response = client.post(
        "/api/drafts",
        json={"operations": [{"op": "create_collection", "slug": "evil", "name": "Evil"}]},
        headers={"X-CRM-Agent-Key": "wrong-key"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    assert client.get("/api/drafts", headers=agent_headers()).json()["total"] == 0
    assert client.get("/api/navigation", headers=agent_headers()).json()["sections"] == []


def test_missing_credentials_return_401(client):
    response = client.get("/api/navigation")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_login_returns_jwt_and_rejects_bad_password(client):
    headers = login(client)
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["email"] == "admin@example.com"
    assert me["is_superadmin"] is True

    response = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    failures = audit_entries(client, operation="auth.login", result="failure")
    assert failures


def test_user_without_permission_gets_403_and_failure_is_audited(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "manager-pass"},
        headers=admin_headers,
    )
    user_headers = login(client, "manager@example.com", "manager-pass")

    response = client.get("/api/collections/deals/records", headers=user_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"

    failures = audit_entries(client, result="failure", actor_id="manager@example.com")
    assert any(
        entry["operation"] == "record.list" and entry["details"]["code"] == "FORBIDDEN"
        for entry in failures
    )


def test_user_sees_only_granted_sections(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    user = client.post(
        "/api/users",
        json={"email": "viewer@example.com", "password": "viewer-pass"},
        headers=admin_headers,
    ).json()
    granted = client.put(
        f"/api/users/{user['id']}/permissions",
        json={"collection": "deals", "can_read": True, "can_write": False},
        headers=admin_headers,
    )
    assert granted.status_code == 200

    user_headers = login(client, "viewer@example.com", "viewer-pass")
    payload = navigation(client, headers=user_headers)
    assert [section["slug"] for section in payload["sections"]] == ["deals"]
    assert [node["collection_slug"] for node in payload["menu"]] == ["deals"]
    visible = client.get("/api/collections", headers=user_headers).json()["items"]
    assert [item["slug"] for item in visible] == ["deals"]

    forbidden = client.get("/api/collections/clients", headers=user_headers)
    assert forbidden.status_code == 403

    read_only = insert_record(
        client,
        "deals",
        {"title": "Сделка"},
        headers=user_headers,
    )
    assert read_only.status_code == 403

    writable = client.put(
        f"/api/users/{user['id']}/permissions",
        json={"collection": "deals", "can_read": True, "can_write": True},
        headers=admin_headers,
    )
    assert writable.status_code == 200
    created = insert_record(client, "deals", {"title": "Сделка"}, headers=user_headers)
    assert created.status_code == 201
    assert created.json()["created_by"] == "viewer@example.com"

    revoked = client.delete(f"/api/users/{user['id']}/permissions/deals", headers=admin_headers)
    assert revoked.status_code == 204
    assert client.get("/api/collections/deals", headers=user_headers).status_code == 403


def test_regular_user_cannot_manage_users_or_modules(client, admin_headers):
    client.post(
        "/api/users",
        json={"email": "plain@example.com", "password": "plain-pass"},
        headers=admin_headers,
    )
    user_headers = login(client, "plain@example.com", "plain-pass")
    assert client.get("/api/users", headers=user_headers).status_code == 403
    assert client.get("/api/modules", headers=user_headers).status_code == 403
    assert client.get("/api/audit", headers=user_headers).status_code == 403


def test_navigation_reports_read_and_write_rights(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    user = client.post(
        "/api/users",
        json={"email": "reader@example.com", "password": "reader-pass"},
        headers=admin_headers,
    ).json()
    client.put(
        f"/api/users/{user['id']}/permissions",
        json={"collection": "deals", "can_read": True, "can_write": False},
        headers=admin_headers,
    )
    user_headers = login(client, "reader@example.com", "reader-pass")

    section = navigation(client, headers=user_headers)["sections"][0]
    assert section["slug"] == "deals"
    assert section["can_read"] is True
    assert section["can_write"] is False

    node = navigation(client, headers=user_headers)["menu"][0]
    assert node["collection_slug"] == "deals"
    assert node["can_read"] is True
    assert node["can_write"] is False

    admin_section = next(
        item for item in navigation(client, headers=admin_headers)["sections"] if item["slug"] == "deals"
    )
    assert admin_section["can_read"] is True
    assert admin_section["can_write"] is True

    agent_section = next(
        item for item in navigation(client)["sections"] if item["slug"] == "deals"
    )
    assert agent_section["can_read"] is True
    assert agent_section["can_write"] is True

    client.put(
        f"/api/users/{user['id']}/permissions",
        json={"collection": "deals", "can_read": True, "can_write": True},
        headers=admin_headers,
    )
    assert navigation(client, headers=user_headers)["sections"][0]["can_write"] is True
