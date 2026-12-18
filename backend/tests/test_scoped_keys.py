from __future__ import annotations

import json

from helpers import (
    FIELD_MODULES_DIR,
    agent_headers,
    audit_entries,
    insert_record,
    list_records,
    login,
    make_collection,
)

from crm_core.cli import main as cli_main
from crm_core.config import get_settings


def _create_key(client, admin_headers, scopes: list[str], name: str = "reader") -> dict:
    response = client.post(
        "/api/keys",
        json={"name": name, "scopes": scopes},
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_scoped_key_allows_only_granted_scope_and_audits_actor(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    created = _create_key(client, admin_headers, ["records:read:deals"])
    assert created["key"].startswith("crm_")
    assert created["scopes"] == ["records:read:deals"]
    assert "key_hash" not in created

    headers = {"X-API-Key": created["key"]}
    listed = client.get("/api/collections/deals/records", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 0

    other = client.get("/api/collections/clients/records", headers=headers)
    assert other.status_code == 403
    assert other.json()["error"]["code"] == "FORBIDDEN_SCOPE"
    assert other.json()["error"]["details"]["required_scope"] == "records:read:clients"

    write = insert_record(client, "deals", {"title": "Сделка"}, headers=headers)
    assert write.status_code == 403
    assert write.json()["error"]["code"] == "FORBIDDEN_SCOPE"
    assert write.json()["error"]["details"]["required_scope"] == "records:write:deals"
    assert list_records(client, "deals")["total"] == 0

    draft = client.post(
        "/api/drafts",
        json={"operations": [{"op": "create_collection", "slug": "x", "name": "X"}]},
        headers=headers,
    )
    assert draft.status_code == 403
    assert draft.json()["error"]["code"] == "FORBIDDEN_SCOPE"
    assert draft.json()["error"]["details"]["required_scope"] == "schema:draft"

    listed_keys = client.get("/api/keys", headers=admin_headers)
    assert listed_keys.status_code == 200
    assert all("key" not in item and "key_hash" not in item for item in listed_keys.json()["items"])


def test_revoked_key_is_rejected_and_audited(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки")
    created = _create_key(client, admin_headers, ["records:read:*"])
    key_id = created["id"]
    headers = {"X-CRM-Agent-Key": created["key"]}
    assert client.get("/api/collections/deals/records", headers=headers).status_code == 200

    revoked = client.delete(f"/api/keys/{key_id}", headers=admin_headers)
    assert revoked.status_code == 200
    assert revoked.json()["revoked_at"] is not None

    denied = client.get("/api/collections/deals/records", headers=headers)
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "UNAUTHORIZED"

    failures = audit_entries(
        client,
        headers=admin_headers,
        operation="auth.agent_key",
        result="failure",
    )
    assert any(
        entry["target"] == f"api_key:{key_id}"
        and entry["actor_type"] == "agent"
        and entry["details"]["key_id"] == key_id
        for entry in failures
    )


def test_legacy_env_key_is_scoped_agent_without_superadmin_and_key_id_in_audit(
    client,
    admin_headers,
):
    me = client.get("/api/auth/me", headers=agent_headers())
    assert me.status_code == 200
    payload = me.json()
    assert payload["actor_type"] == "agent"
    assert payload["is_superadmin"] is False
    assert payload["legacy_key"] is True
    assert payload["key_id"] is not None
    assert "admin:*" in payload["scopes"]
    assert "records:read:*" in payload["scopes"]

    keys = client.get("/api/keys", headers=admin_headers).json()["items"]
    legacy = [item for item in keys if item["legacy"]]
    assert legacy
    assert legacy[0]["id"] == payload["key_id"]

    make_collection(client, slug="deals", name="Сделки")
    entries = audit_entries(client, headers=admin_headers, operation="draft.apply")
    assert entries
    assert entries[0]["actor_type"] == "agent"
    assert entries[0]["actor_id"] == "agent"
    assert entries[0]["details"]["key_id"] == payload["key_id"]
    assert entries[0]["details"]["legacy"] is True


def test_keys_cli_create_list_revoke(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli-keys.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    get_settings.cache_clear()
    try:
        assert cli_main(["init"]) == 0
        capsys.readouterr()
        assert cli_main(["keys", "create", "--name", "cli-key", "--scopes", "records:read:deals"]) == 0
        created = json.loads(capsys.readouterr().out)
        assert created["key"].startswith("crm_")
        assert created["scopes"] == ["records:read:deals"]

        assert cli_main(["keys", "list"]) == 0
        listed = json.loads(capsys.readouterr().out)
        assert any(item["id"] == created["id"] and "key" not in item for item in listed["items"])

        assert cli_main(["keys", "revoke", str(created["id"])]) == 0
        revoked = json.loads(capsys.readouterr().out)
        assert revoked["revoked_at"] is not None
    finally:
        get_settings.cache_clear()


def test_key_expiry_is_enforced(tmp_path):
    from fastapi.testclient import TestClient
    from helpers import build_app, make_settings

    settings = make_settings(tmp_path, name="expiry.db")
    app = build_app(settings)
    with TestClient(app) as client:
        admin = login(client)
        make_collection(client, slug="deals", name="Сделки")
        created = client.post(
            "/api/keys",
            json={"name": "short", "scopes": ["records:read:*"], "expires_in_days": 1},
            headers=admin,
        ).json()
        assert created["expires_at"] is not None
        denied = client.get(
            "/api/collections/deals/records",
            headers={"X-API-Key": created["key"]},
        )
        assert denied.status_code == 200
