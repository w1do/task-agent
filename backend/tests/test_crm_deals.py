from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _default_pipeline(client: TestClient) -> dict:
    payload = client.get("/api/crm/pipelines", headers=HEADERS).json()
    pipeline_id = payload["items"][0]["id"]
    return client.get(f"/api/crm/pipelines/{pipeline_id}", headers=HEADERS).json()


def _contact_and_company(client: TestClient) -> tuple[int, int]:
    company = client.post("/api/crm/companies", json={"name": "ООО Вектор"}, headers=HEADERS).json()
    contact = client.post(
        "/api/crm/contacts",
        json={"name": "Алексей", "email": "alex@example.com", "company_id": company["id"]},
        headers=HEADERS,
    ).json()
    return contact["id"], company["id"]


def test_create_deal_with_links_amounts_and_audit(client: TestClient, admin_headers) -> None:
    contact_id, company_id = _contact_and_company(client)
    pipeline = _default_pipeline(client)
    created = client.post(
        "/api/crm/deals",
        json={
            "title": "Поставка",
            "contact_id": contact_id,
            "company_id": company_id,
            "amount_minor": 250000,
            "currency": "RUB",
            "tags": ["важное"],
            "custom_fields": {"source": "звонок"},
        },
        headers=HEADERS,
    )
    assert created.status_code == 201, created.text
    deal = created.json()
    assert deal["amount_minor"] == 250000
    assert deal["amount"] == 250000
    assert deal["currency"] == "RUB"
    assert deal["owner"] == "agent"
    assert deal["pipeline_id"] == pipeline["id"]
    assert deal["stage_id"] == pipeline["stages"][0]["id"]
    assert deal["status"] == "open"
    assert deal["tags"] == ["важное"]
    assert deal["custom_fields"] == {"source": "звонок"}

    fetched = client.get(f"/api/crm/deals/{deal['id']}", headers=HEADERS).json()
    assert fetched["contact_id"] == contact_id
    assert fetched["company_id"] == company_id

    updated = client.patch(
        f"/api/crm/deals/{deal['id']}",
        json={"amount_minor": 300000, "currency": "usd", "title": "Поставка 2"},
        headers=HEADERS,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["amount_minor"] == 300000
    assert updated.json()["currency"] == "USD"

    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert {"crm.deal.create", "crm.deal.update"} <= operations


def test_deal_filters_pagination_and_aggregate(client: TestClient) -> None:
    contact_id, company_id = _contact_and_company(client)
    pipeline = _default_pipeline(client)
    second_stage = pipeline["stages"][1]
    first = client.post(
        "/api/crm/deals",
        json={"title": "Первая", "amount_minor": 100, "owner": "ivan"},
        headers=HEADERS,
    ).json()
    second = client.post(
        "/api/crm/deals",
        json={
            "title": "Вторая",
            "contact_id": contact_id,
            "company_id": company_id,
            "amount_minor": 250,
            "owner": "maria",
            "tags": ["beta"],
        },
        headers=HEADERS,
    ).json()
    moved = client.post(
        f"/api/crm/deals/{second['id']}/stage",
        json={"stage_id": second_stage["id"]},
        headers=HEADERS,
    )
    assert moved.status_code == 200

    by_owner = client.get("/api/crm/deals", params={"owner": "maria"}, headers=HEADERS).json()
    assert [item["id"] for item in by_owner["items"]] == [second["id"]]
    by_stage = client.get(
        "/api/crm/deals",
        params={"stage_id": second_stage["id"]},
        headers=HEADERS,
    ).json()
    assert [item["id"] for item in by_stage["items"]] == [second["id"]]
    by_tag = client.get("/api/crm/deals", params={"tag": "beta"}, headers=HEADERS).json()
    assert [item["id"] for item in by_tag["items"]] == [second["id"]]
    searched = client.get("/api/crm/deals", params={"q": "первая"}, headers=HEADERS).json()
    assert [item["id"] for item in searched["items"]] == [first["id"]]

    page = client.get("/api/crm/deals", params={"limit": 1}, headers=HEADERS).json()
    assert page["total"] == 2
    assert len(page["items"]) == 1
    assert page["next_cursor"] is not None
    rest = client.get(
        "/api/crm/deals",
        params={"limit": 1, "cursor": page["next_cursor"]},
        headers=HEADERS,
    ).json()
    assert len(rest["items"]) == 1
    assert rest["next_cursor"] is None

    aggregate = client.get("/api/crm/deals/aggregate", headers=HEADERS).json()
    assert aggregate["count"] == 2
    assert aggregate["amount_minor"] == 350
    statuses = {item["status"]: item for item in aggregate["items"]}
    assert statuses["open"]["amount_minor"] == 350


def test_deal_stage_required_fields_and_lost_reason(client: TestClient) -> None:
    pipeline = client.post(
        "/api/crm/pipelines",
        json={
            "name": "Особая",
            "stages": [
                {"name": "Новая", "kind": "open", "probability": 10},
                {
                    "name": "Согласование",
                    "kind": "open",
                    "probability": 50,
                    "required_fields": ["amount_minor", "contact_id"],
                },
                {"name": "Проиграна", "kind": "lost", "probability": 0},
            ],
        },
        headers=HEADERS,
    )
    assert pipeline.status_code == 201, pipeline.text
    pipeline = pipeline.json()
    stages = pipeline["stages"]
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Без контакта", "pipeline_id": pipeline["id"]},
        headers=HEADERS,
    ).json()
    missing = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "STAGE_REQUIRED_FIELDS"
    assert set(missing.json()["error"]["details"]["fields"]) == {"amount_minor", "contact_id"}
    contact = client.post(
        "/api/crm/contacts",
        json={"name": "Контакт"},
        headers=HEADERS,
    ).json()
    client.patch(
        f"/api/crm/deals/{deal['id']}",
        json={"contact_id": contact["id"]},
        headers=HEADERS,
    )
    moved = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    assert moved.status_code == 422
    assert moved.json()["error"]["details"]["fields"] == ["amount_minor"]
    client.patch(
        f"/api/crm/deals/{deal['id']}",
        json={"amount_minor": 5000},
        headers=HEADERS,
    )
    moved = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    assert moved.status_code == 200
    lost = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[2]["id"]},
        headers=HEADERS,
    )
    assert lost.status_code == 422
    assert lost.json()["error"]["code"] == "LOST_REASON_REQUIRED"
    lost = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[2]["id"], "lost_reason": "Дорого"},
        headers=HEADERS,
    )
    assert lost.status_code == 200
    assert lost.json()["status"] == "lost"
    assert lost.json()["lost_reason"] == "Дорого"


def test_deal_soft_delete_restore_and_idempotency(client: TestClient) -> None:
    first = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "amount_minor": 100},
        headers={**HEADERS, "Idempotency-Key": "deal-key"},
    )
    assert first.status_code == 201
    second = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "amount_minor": 100},
        headers={**HEADERS, "Idempotency-Key": "deal-key"},
    )
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    deal_id = first.json()["id"]
    assert client.delete(f"/api/crm/deals/{deal_id}", headers=HEADERS).status_code == 204
    assert client.get(f"/api/crm/deals/{deal_id}", headers=HEADERS).status_code == 404
    assert client.get("/api/crm/deals", headers=HEADERS).json()["total"] == 0
    trash = client.get("/api/crm/deals", params={"trash": "true"}, headers=HEADERS).json()
    assert trash["total"] == 1
    restored = client.post(f"/api/crm/deals/{deal_id}/restore", headers=HEADERS)
    assert restored.status_code == 200
    assert restored.json()["id"] == deal_id
    invalid = client.post(
        "/api/crm/deals",
        json={"title": "Плохая", "amount_minor": "много"},
        headers=HEADERS,
    )
    assert invalid.status_code == 422
    bad_contact = client.post(
        "/api/crm/deals",
        json={"title": "Плохая", "contact_id": 999},
        headers=HEADERS,
    )
    assert bad_contact.status_code == 409
    assert bad_contact.json()["error"]["code"] == "INVALID_REFERENCE"
