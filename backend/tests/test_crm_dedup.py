from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries, build_app, login, make_settings

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _contact(client: TestClient, **payload) -> dict:
    response = client.post(
        "/api/crm/contacts",
        json={"name": "Контакт", **payload},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_find_and_merge_duplicate_contacts_moves_relations(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, attachments_dir=tmp_path / "attachments")
    app = build_app(settings)
    with TestClient(app) as client:
        admin_headers = login(client)
        primary = _contact(
            client,
            name="Иван",
            email="ivan@example.com",
            phone="+7 999 000-00-01",
            tags=["a"],
        )
        duplicate = _contact(
            client,
            name="Иван Петров",
            phone="+79990000001",
            tags=["b"],
            custom_fields={"source": "site"},
        )
        deal = client.post(
            "/api/crm/deals",
            json={"title": "Сделка", "contact_id": duplicate["id"]},
            headers=HEADERS,
        )
        assert deal.status_code == 201, deal.text
        task = client.post(
            "/api/crm/tasks",
            json={"title": "Задача", "contact_id": duplicate["id"]},
            headers=HEADERS,
        )
        assert task.status_code == 201, task.text
        comment = client.post(
            f"/api/crm/timeline/contact/{duplicate['id']}/comments",
            json={"body": "Заметка о дубле"},
            headers=HEADERS,
        )
        assert comment.status_code == 201, comment.text
        upload = client.post(
            "/api/crm/attachments",
            data={"entity_type": "contact", "entity_id": str(duplicate["id"])},
            files={"file": ("file.txt", b"content", "text/plain")},
            headers=HEADERS,
        )
        assert upload.status_code == 201, upload.text

        found = client.get(
            "/api/crm/duplicates",
            params={"entity_type": "contact"},
            headers=HEADERS,
        )
        assert found.status_code == 200, found.text
        groups = found.json()["groups"]
        assert len(groups) == 1
        assert {item["id"] for item in groups[0]["items"]} == {primary["id"], duplicate["id"]}
        assert any(item.startswith("phone:") for item in groups[0]["matched"])

        merged = client.post(
            "/api/crm/duplicates/merge",
            json={
                "entity_type": "contact",
                "primary_id": primary["id"],
                "duplicate_id": duplicate["id"],
                "field_rules": {"email": "primary"},
            },
            headers=HEADERS,
        )
        assert merged.status_code == 200, merged.text
        payload = merged.json()
        assert payload["primary"]["id"] == primary["id"]
        assert payload["primary"]["email"] == "ivan@example.com"
        assert set(payload["primary"]["tags"]) == {"a", "b"}
        assert payload["primary"]["custom_fields"] == {"source": "site"}
        assert payload["moved"]["deals"] == 1
        assert payload["moved"]["tasks"] == 1
        assert payload["moved"]["comments"] == 1
        assert payload["moved"]["attachments"] == 1

        assert client.get(f"/api/crm/contacts/{duplicate['id']}", headers=HEADERS).status_code == 404
        trash = client.get("/api/crm/contacts", params={"trash": "true"}, headers=HEADERS).json()
        assert trash["total"] == 1
        assert trash["items"][0]["merged_into_id"] == primary["id"]
        deals = client.get("/api/crm/deals", headers=HEADERS).json()
        assert deals["items"][0]["contact_id"] == primary["id"]
        tasks = client.get("/api/crm/tasks", headers=HEADERS).json()
        assert tasks["items"][0]["contact_id"] == primary["id"]
        timeline = client.get(f"/api/crm/timeline/contact/{primary['id']}", headers=HEADERS).json()
        assert timeline["total"] >= 1
        attachments = client.get(
            "/api/crm/attachments",
            params={"entity_type": "contact", "entity_id": primary["id"]},
            headers=HEADERS,
        ).json()
        assert attachments["total"] == 1

        history = client.get(
            "/api/crm/merges",
            params={"entity_type": "contact", "entity_id": primary["id"]},
            headers=HEADERS,
        )
        assert history.status_code == 200, history.text
        assert history.json()["total"] == 1
        entry = history.json()["items"][0]
        assert entry["primary_id"] == primary["id"]
        assert entry["duplicate_id"] == duplicate["id"]
        operations = {item["operation"] for item in audit_entries(client, headers=admin_headers)}
        assert "crm.contact.merge" in operations

        again = client.post(
            "/api/crm/duplicates/merge",
            json={
                "entity_type": "contact",
                "primary_id": primary["id"],
                "duplicate_id": duplicate["id"],
            },
            headers=HEADERS,
        )
        assert again.status_code == 409
        assert again.json()["error"]["code"] == "MERGE_CONFLICT"


def test_company_duplicates_by_domain_and_field_rules(client: TestClient) -> None:
    first = client.post(
        "/api/crm/companies",
        json={"name": "Ромашка", "domain": "https://www.romashka.ru/about", "email": "old@romashka.ru"},
        headers=HEADERS,
    ).json()
    second = client.post(
        "/api/crm/companies",
        json={
            "name": "Ромашка LLC",
            "domain": "romashka.ru",
            "email": "new@romashka.ru",
            "phone": "+74950000000",
        },
        headers=HEADERS,
    ).json()
    contact = client.post(
        "/api/crm/contacts",
        json={"name": "Сотрудник", "company_id": second["id"]},
        headers=HEADERS,
    ).json()
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Договор", "company_id": second["id"]},
        headers=HEADERS,
    ).json()
    found = client.get(
        "/api/crm/duplicates",
        params={"entity_type": "company", "threshold": 0.5},
        headers=HEADERS,
    ).json()
    assert found["total"] == 1
    merged = client.post(
        "/api/crm/duplicates/merge",
        json={
            "entity_type": "company",
            "primary_id": first["id"],
            "duplicate_id": second["id"],
            "field_rules": {"phone": "duplicate", "email": "duplicate"},
        },
        headers=HEADERS,
    )
    assert merged.status_code == 200, merged.text
    payload = merged.json()
    assert payload["primary"]["phone"] == "+74950000000"
    assert payload["primary"]["email"] == "new@romashka.ru"
    assert payload["moved"]["contacts"] == 1
    assert payload["moved"]["deals"] == 1
    moved_contact = client.get(f"/api/crm/contacts/{contact['id']}", headers=HEADERS).json()
    assert moved_contact["company_id"] == first["id"]
    moved_deal = client.get(f"/api/crm/deals/{deal['id']}", headers=HEADERS).json()
    assert moved_deal["company_id"] == first["id"]
