from __future__ import annotations

import json

from helpers import (
    FIELD_MODULES_DIR,
    audit_entries,
    create_draft,
    insert_record,
    list_records,
    make_collection,
)

from crm_core.cli import main as cli_main
from crm_core.config import get_settings


def _tenant_headers(headers: dict[str, str], slug: str) -> dict[str, str]:
    return {**headers, "X-Tenant": slug}


def _create_tenant(client, admin_headers, slug: str, name: str) -> dict:
    response = client.post(
        "/api/tenants",
        json={"slug": slug, "name": name},
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_user_in_tenant(
    client,
    admin_headers,
    tenant: str,
    email: str,
    password: str,
    display_name: str,
) -> dict:
    response = client.post(
        "/api/users",
        json={"email": email, "password": password, "display_name": display_name},
        headers=_tenant_headers(admin_headers, tenant),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login_in_tenant(client, tenant: str, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"X-Tenant": tenant},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_key(client, admin_headers, tenant: str, scopes: list[str]) -> dict:
    response = client.post(
        "/api/keys",
        json={"name": f"key-{tenant}", "scopes": scopes},
        headers=_tenant_headers(admin_headers, tenant),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _setup_tenant_collections(client, headers: dict[str, str], prefix: str) -> tuple[dict, dict]:
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[{"key": "title", "label": "Название", "type": "text", "required": True}],
        headers=headers,
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": "restrict"},
            },
        ],
        headers=headers,
    )
    company = insert_record(
        client,
        "companies",
        {"title": f"Company {prefix}"},
        headers=headers,
    )
    assert company.status_code == 201, company.text
    deal = insert_record(
        client,
        "deals",
        {"title": f"Deal {prefix}", "amount": 10, "company": company.json()["id"]},
        headers=headers,
    )
    assert deal.status_code == 201, deal.text
    return company.json(), deal.json()


def test_default_tenant_and_tenant_management(client, admin_headers):
    listed = client.get("/api/tenants", headers=admin_headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert [item["slug"] for item in items] == ["default"]

    created = _create_tenant(client, admin_headers, "Acme", "Acme Corp")
    assert created["slug"] == "acme"
    duplicate = client.post(
        "/api/tenants",
        json={"slug": "acme", "name": "Other"},
        headers=admin_headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NAME_CONFLICT"
    invalid = client.post(
        "/api/tenants",
        json={"slug": "bad slug; DROP TABLE tenants", "name": "Bad"},
        headers=admin_headers,
    )
    assert invalid.status_code == 422

    listed = client.get("/api/tenants", headers=admin_headers).json()
    assert {item["slug"] for item in listed["items"]} == {"default", "acme"}

    key_headers = {"X-API-Key": _create_key(client, admin_headers, "default", ["records:read:*"])["key"]}
    denied = client.get("/api/tenants", headers=key_headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"


def test_same_unique_keys_and_isolated_data(client, admin_headers):
    _create_tenant(client, admin_headers, "alpha", "Alpha")
    _create_tenant(client, admin_headers, "beta", "Beta")
    alpha_admin = _tenant_headers(admin_headers, "alpha")
    beta_admin = _tenant_headers(admin_headers, "beta")

    _create_user_in_tenant(client, admin_headers, "alpha", "shared@example.com", "alpha-pass", "Alpha User")
    _create_user_in_tenant(client, admin_headers, "beta", "shared@example.com", "beta-pass", "Beta User")
    duplicate = client.post(
        "/api/users",
        json={"email": "shared@example.com", "password": "alpha-pass"},
        headers=alpha_admin,
    )
    assert duplicate.status_code == 409

    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "code", "label": "Код", "type": "text", "config": {"unique": True}},
        ],
        headers=alpha_admin,
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "code", "label": "Код", "type": "text", "config": {"unique": True}},
        ],
        headers=beta_admin,
    )
    menu_duplicate = create_draft(
        client,
        [{"op": "upsert_menu_item", "label": "Сделки", "collection": "deals"}],
        headers=alpha_admin,
    )
    assert menu_duplicate["status"] == "pending"

    alpha_key = _create_key(
        client,
        admin_headers,
        "alpha",
        ["records:read:deals", "records:write:deals", "records:delete:deals"],
    )
    beta_key = _create_key(
        client,
        admin_headers,
        "beta",
        ["records:read:deals", "records:write:deals", "records:delete:deals"],
    )
    alpha_key_headers = {"X-API-Key": alpha_key["key"]}
    beta_key_headers = {"X-API-Key": beta_key["key"]}

    alpha_record = insert_record(
        client,
        "deals",
        {"title": "Alpha deal", "code": "SAME-CODE"},
        headers=alpha_key_headers,
    )
    assert alpha_record.status_code == 201, alpha_record.text
    beta_record = insert_record(
        client,
        "deals",
        {"title": "Beta deal", "code": "SAME-CODE"},
        headers=beta_key_headers,
    )
    assert beta_record.status_code == 201, beta_record.text

    alpha_list = list_records(client, "deals", headers=alpha_key_headers)
    beta_list = list_records(client, "deals", headers=beta_key_headers)
    assert [item["data"]["title"] for item in alpha_list["items"]] == ["Alpha deal"]
    assert [item["data"]["title"] for item in beta_list["items"]] == ["Beta deal"]

    leaked = client.get(
        f"/api/collections/deals/records/{beta_record.json()['id']}",
        headers=alpha_key_headers,
    )
    assert leaked.status_code == 404
    assert leaked.json()["error"]["code"] == "NOT_FOUND"
    update_leak = client.patch(
        f"/api/collections/deals/records/{beta_record.json()['id']}",
        json={"title": "Hacked"},
        headers=alpha_key_headers,
    )
    assert update_leak.status_code == 404
    delete_leak = client.delete(
        f"/api/collections/deals/records/{beta_record.json()['id']}",
        headers=alpha_key_headers,
    )
    assert delete_leak.status_code == 404

    assert client.get(
        "/api/collections/deals/records",
        headers={**alpha_key_headers, "X-Tenant": "beta"},
    ).status_code == 403
    assert client.get(
        "/api/collections/deals/records",
        headers={**beta_key_headers, "X-Tenant": "alpha"},
    ).status_code == 403

    alpha_login = _login_in_tenant(client, "alpha", "shared@example.com", "alpha-pass")
    beta_login = _login_in_tenant(client, "beta", "shared@example.com", "beta-pass")
    assert client.get("/api/auth/me", headers=alpha_login).json()["display_name"] == "Alpha User"
    assert client.get("/api/auth/me", headers=beta_login).json()["display_name"] == "Beta User"
    assert client.get("/api/auth/me", headers={**alpha_login, "X-Tenant": "beta"}).status_code == 403

    keys_alpha = client.get("/api/keys", headers=alpha_admin).json()["items"]
    keys_beta = client.get("/api/keys", headers=beta_admin).json()["items"]
    assert {item["id"] for item in keys_alpha} == {alpha_key["id"]}
    assert {item["id"] for item in keys_beta} == {beta_key["id"]}
    assert client.delete(f"/api/keys/{alpha_key['id']}", headers=beta_admin).status_code == 404


def test_drafts_audit_search_aggregations_and_relations_are_isolated(client, admin_headers):
    _create_tenant(client, admin_headers, "alpha", "Alpha")
    _create_tenant(client, admin_headers, "beta", "Beta")
    alpha_admin = _tenant_headers(admin_headers, "alpha")
    beta_admin = _tenant_headers(admin_headers, "beta")
    alpha_company, alpha_deal = _setup_tenant_collections(client, alpha_admin, "alpha")
    beta_company, _beta_deal = _setup_tenant_collections(client, beta_admin, "beta")

    alpha_draft = create_draft(
        client,
        [{"op": "upsert_menu_item", "label": "Alpha menu", "collection": "deals"}],
        headers=alpha_admin,
    )
    assert client.get(f"/api/drafts/{alpha_draft['id']}", headers=beta_admin).status_code == 404
    assert client.post(f"/api/drafts/{alpha_draft['id']}/apply", headers=beta_admin).status_code == 404
    beta_drafts = client.get("/api/drafts", headers=beta_admin).json()
    assert all(item["id"] != alpha_draft["id"] for item in beta_drafts["items"])

    failure = client.post(
        "/api/auth/login",
        json={"email": "missing@example.com", "password": "wrong-pass"},
        headers={"X-Tenant": "alpha"},
    )
    assert failure.status_code == 401
    alpha_audit = audit_entries(client, headers=alpha_admin, limit=200)
    beta_audit = audit_entries(client, headers=beta_admin, limit=200)
    assert any(entry["operation"] == "draft.apply" for entry in alpha_audit)
    assert all(entry["target"] != f"draft:{alpha_draft['id']}" for entry in beta_audit)
    assert all(entry["operation"] != "auth.login" for entry in beta_audit)

    alpha_headers = _tenant_headers(admin_headers, "alpha")
    search_alpha = list_records(client, "deals", params={"q": "Deal alpha"}, headers=alpha_headers)
    search_beta = list_records(client, "deals", params={"q": "Deal alpha"}, headers=beta_admin)
    assert search_alpha["total"] == 1
    assert search_beta["total"] == 0

    aggregate_alpha = client.get(
        "/api/collections/deals/aggregate",
        params=[("metric", "count"), ("metric", "sum:amount")],
        headers=alpha_admin,
    )
    aggregate_beta = client.get(
        "/api/collections/deals/aggregate",
        params=[("metric", "count"), ("metric", "sum:amount")],
        headers=beta_admin,
    )
    assert aggregate_alpha.status_code == 200
    assert aggregate_beta.status_code == 200
    assert aggregate_alpha.json()["metrics"]["count"] == 1
    assert aggregate_alpha.json()["metrics"]["sum:amount"] == 10
    assert aggregate_beta.json()["metrics"]["count"] == 1
    assert aggregate_beta.json()["metrics"]["sum:amount"] == 10

    expanded = client.get(
        f"/api/collections/deals/records/{alpha_deal['id']}",
        params={"include": "company"},
        headers=alpha_admin,
    )
    assert expanded.status_code == 200
    assert expanded.json()["data"]["company"] == alpha_company["id"]

    cross_reference = insert_record(
        client,
        "deals",
        {"title": "Cross", "company": beta_company["id"]},
        headers=alpha_admin,
    )
    assert cross_reference.status_code == 422
    assert "company" in cross_reference.json()["error"]["details"]["fields"]
def test_settings_are_scoped_per_tenant(client, admin_headers):
    _create_tenant(client, admin_headers, "alpha", "Alpha")
    _create_tenant(client, admin_headers, "beta", "Beta")
    alpha_admin = _tenant_headers(admin_headers, "alpha")
    beta_admin = _tenant_headers(admin_headers, "beta")

    updated = client.put("/api/settings", json={"auto_mode": True}, headers=alpha_admin)
    assert updated.status_code == 200
    assert updated.json()["auto_mode"] is True
    assert client.get("/api/settings", headers=beta_admin).json()["auto_mode"] is False
    assert client.get("/api/settings", headers=admin_headers).json()["auto_mode"] is False


def test_tenants_cli_create_and_list(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "cli-tenants.db"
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
        assert cli_main(["tenants", "create", "--slug", "acme", "--name", "Acme"]) == 0
        created = json.loads(capsys.readouterr().out)
        assert created["slug"] == "acme"
        assert cli_main(["tenants", "list"]) == 0
        listed = json.loads(capsys.readouterr().out)
        assert {item["slug"] for item in listed["items"]} == {"default", "acme"}
    finally:
        get_settings.cache_clear()
