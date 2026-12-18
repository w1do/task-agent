from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _company(client: TestClient, **payload) -> dict:
    body = {"name": "ООО Ромашка", "domain": "romashka.ru", **payload}
    response = client.post("/api/crm/companies", json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _contact(client: TestClient, **payload) -> dict:
    body = {"first_name": "Иван", "last_name": "Петров", "email": "ivan@example.com", **payload}
    response = client.post("/api/crm/contacts", json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_company_and_contact_crud_with_relation(client: TestClient, admin_headers) -> None:
    company = _company(client, tags=["клиент"], custom_fields={"segment": "b2b"})
    assert company["name"] == "ООО Ромашка"
    assert company["tags"] == ["клиент"]
    assert company["custom_fields"] == {"segment": "b2b"}

    contact = _contact(client, company_id=company["id"], phone="+79990000000", tags=["vip"])
    assert contact["company_id"] == company["id"]
    assert contact["name"] == "Иван Петров"
    assert contact["owner"] == "agent"

    fetched = client.get(f"/api/crm/contacts/{contact['id']}", headers=HEADERS)
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "ivan@example.com"

    updated = client.patch(
        f"/api/crm/contacts/{contact['id']}",
        json={"position": "Директор", "custom_fields": {"source": "сайт"}},
        headers=HEADERS,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["position"] == "Директор"
    assert updated.json()["custom_fields"] == {"source": "сайт"}

    company_updated = client.patch(
        f"/api/crm/companies/{company['id']}",
        json={"phone": "+74950000000"},
        headers=HEADERS,
    )
    assert company_updated.status_code == 200
    assert company_updated.json()["phone"] == "+74950000000"

    entries = audit_entries(client, headers=admin_headers)
    operations = {entry["operation"] for entry in entries}
    assert {"crm.company.create", "crm.contact.create", "crm.contact.update"} <= operations


def test_contact_filters_search_and_cursor_pagination(client: TestClient) -> None:
    company = _company(client)
    other = _company(client, name="ИП Иванов")
    first = _contact(client, email="a@example.com", phone="111", tags=["alpha"])
    second = _contact(
        client,
        first_name="Мария",
        last_name="Сидорова",
        email="b@example.com",
        phone="222",
        company_id=company["id"],
        tags=["beta"],
    )
    third = _contact(
        client,
        first_name="Пётр",
        last_name="Васильев",
        email="c@example.com",
        phone="333",
        company_id=other["id"],
    )

    by_company = client.get(
        "/api/crm/contacts",
        params={"company_id": company["id"]},
        headers=HEADERS,
    ).json()
    assert [item["id"] for item in by_company["items"]] == [second["id"]]

    by_tag = client.get("/api/crm/contacts", params={"tag": "alpha"}, headers=HEADERS).json()
    assert [item["id"] for item in by_tag["items"]] == [first["id"]]

    searched = client.get("/api/crm/contacts", params={"q": "сидор"}, headers=HEADERS).json()
    assert [item["id"] for item in searched["items"]] == [second["id"]]

    page_one = client.get("/api/crm/contacts", params={"limit": 2}, headers=HEADERS).json()
    assert page_one["total"] == 3
    assert len(page_one["items"]) == 2
    assert page_one["next_cursor"] is not None
    page_two = client.get(
        "/api/crm/contacts",
        params={"limit": 2, "cursor": page_one["next_cursor"]},
        headers=HEADERS,
    ).json()
    assert len(page_two["items"]) == 1
    assert page_two["next_cursor"] is None
    assert {item["id"] for item in page_one["items"] + page_two["items"]} == {
        first["id"],
        second["id"],
        third["id"],
    }


def test_contact_soft_delete_restore_and_audit(client: TestClient, admin_headers) -> None:
    contact = _contact(client)
    deleted = client.delete(f"/api/crm/contacts/{contact['id']}", headers=HEADERS)
    assert deleted.status_code == 204, deleted.text
    assert client.get(f"/api/crm/contacts/{contact['id']}", headers=HEADERS).status_code == 404
    active = client.get("/api/crm/contacts", headers=HEADERS).json()
    assert active["total"] == 0
    trash = client.get("/api/crm/contacts", params={"trash": "true"}, headers=HEADERS).json()
    assert trash["total"] == 1
    assert trash["items"][0]["deleted_at"] is not None
    restored = client.post(f"/api/crm/contacts/{contact['id']}/restore", headers=HEADERS)
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    assert client.get("/api/crm/contacts", headers=HEADERS).json()["total"] == 1
    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert {"crm.contact.delete", "crm.contact.restore"} <= operations


def test_company_delete_restricted_when_deals_exist(client: TestClient) -> None:
    company = _company(client)
    contact = _contact(client, company_id=company["id"])
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "company_id": company["id"], "contact_id": contact["id"]},
        headers=HEADERS,
    )
    assert deal.status_code == 201, deal.text
    restricted = client.delete(f"/api/crm/companies/{company['id']}", headers=HEADERS)
    assert restricted.status_code == 409
    assert restricted.json()["error"]["code"] == "RECORD_IN_USE"
    assert client.get(f"/api/crm/companies/{company['id']}", headers=HEADERS).status_code == 200
    restricted_contact = client.delete(f"/api/crm/contacts/{contact['id']}", headers=HEADERS)
    assert restricted_contact.status_code == 409


def test_create_contact_idempotency_and_validation(client: TestClient) -> None:
    payload = {"name": "Анна", "email": "anna@example.com"}
    first = client.post(
        "/api/crm/contacts",
        json=payload,
        headers={**HEADERS, "Idempotency-Key": "contact-key-1"},
    )
    assert first.status_code == 201
    second = client.post(
        "/api/crm/contacts",
        json=payload,
        headers={**HEADERS, "Idempotency-Key": "contact-key-1"},
    )
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    assert client.get("/api/crm/contacts", headers=HEADERS).json()["total"] == 1
    conflict = client.post(
        "/api/crm/contacts",
        json={"name": "Другая", "email": "other@example.com"},
        headers={**HEADERS, "Idempotency-Key": "contact-key-1"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    invalid = client.post("/api/crm/contacts", json={}, headers=HEADERS)
    assert invalid.status_code == 422
    bad_company = client.post(
        "/api/crm/contacts",
        json={"name": "Без компании", "company_id": 999},
        headers=HEADERS,
    )
    assert bad_company.status_code == 409
    assert bad_company.json()["error"]["code"] == "INVALID_REFERENCE"
    bad_company_name = client.post("/api/crm/companies", json={"name": ""}, headers=HEADERS)
    assert bad_company_name.status_code == 422
