from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    apply_draft,
    audit_entries,
    build_app,
    collection_schema,
    create_draft,
    insert_record,
    make_collection,
    make_settings,
)


def test_second_draft_from_same_base_version_conflicts(client):
    make_collection(client, slug="deals", name="Сделки")
    first = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "first", "label": "Первое", "type": "text"}],
    )
    second = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "second", "label": "Второе", "type": "text"}],
    )
    assert first["base_version"] == second["base_version"] == 1

    assert apply_draft(client, first["id"]).status_code == 200
    response = apply_draft(client, second["id"])
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "VERSION_CONFLICT"
    assert error["details"]["base_version"] == 1
    assert error["details"]["current_version"] == 2

    stored = client.get(f"/api/drafts/{second['id']}", headers=agent_headers()).json()
    assert stored["status"] == "pending"
    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert "first" in keys and "second" not in keys

    failures = audit_entries(client, operation="draft.apply", result="failure")
    assert any(entry["details"]["code"] == "VERSION_CONFLICT" for entry in failures)


def test_idempotency_key_reuses_draft_and_rejects_another_payload(client):
    operations = [{"op": "create_collection", "slug": "deals", "name": "Сделки"}]
    first = create_draft(client, operations, idempotency_key="abc-123")
    second = create_draft(client, operations, idempotency_key="abc-123")
    assert second["id"] == first["id"]

    conflict = client.post(
        "/api/drafts",
        json={
            "operations": [{"op": "create_collection", "slug": "other", "name": "Другое"}],
            "idempotency_key": "abc-123",
        },
        headers=agent_headers(),
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert len(client.get("/api/drafts", headers=agent_headers()).json()["items"]) == 1


def test_auto_mode_applies_additive_changes_and_waits_for_destructive(client, admin_headers):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "comment", "label": "Комментарий", "type": "text"},
        ],
    )
    assert insert_record(client, "deals", {"title": "Сделка", "comment": "данные"}).status_code == 201

    settings = client.put("/api/settings", json={"auto_mode": True}, headers=admin_headers)
    assert settings.status_code == 200
    assert settings.json()["auto_mode"] is True

    additive = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "phone", "label": "Телефон", "type": "phone"}],
    )
    assert additive["status"] == "applied"
    assert additive["result"]["collections"][0]["action"] == "updated"
    assert collection_schema(client, "deals")["schema_version"] == 2
    assert audit_entries(client, operation="draft.auto_apply")

    destructive = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    assert destructive["status"] == "pending"
    keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert "comment" in keys

    created = create_draft(client, [{"op": "create_collection", "slug": "notes", "name": "Заметки"}])
    assert created["status"] == "applied"


def test_auto_mode_default_comes_from_env(tmp_path):
    app = build_app(make_settings(tmp_path, auto_mode=True, name="auto.db"))
    with TestClient(app) as client:
        assert client.get("/api/settings", headers=agent_headers()).json()["auto_mode"] is True
        make_collection(client, slug="deals", name="Сделки")
        assert collection_schema(client, "deals")["schema_version"] == 1


def test_version_of_unrelated_collection_does_not_block_the_draft(client):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    other = create_draft(
        client,
        [{"op": "add_field", "slug": "clients", "key": "phone", "label": "Телефон", "type": "phone"}],
    )
    assert apply_draft(client, other["id"]).status_code == 200
    assert collection_schema(client, "clients")["schema_version"] == 2

    draft = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"}],
    )
    assert draft["base_version"] == 1
    response = apply_draft(client, draft["id"])
    assert response.status_code == 200, response.text
    assert collection_schema(client, "deals")["schema_version"] == 2


def test_multi_collection_draft_checks_base_version_per_collection(client):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    multi = create_draft(
        client,
        [
            {"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"},
            {"op": "add_field", "slug": "clients", "key": "phone", "label": "Телефон", "type": "phone"},
        ],
    )
    assert multi["base_version"] is None
    assert multi["base_versions"] == {"clients": 1, "deals": 1}

    other = create_draft(
        client,
        [{"op": "add_field", "slug": "clients", "key": "email", "label": "Email", "type": "text"}],
    )
    assert apply_draft(client, other["id"]).status_code == 200

    response = apply_draft(client, multi["id"])
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "VERSION_CONFLICT"
    assert error["details"]["collection"] == "clients"
    assert error["details"]["base_version"] == 1
    assert error["details"]["current_version"] == 2
    deals_keys = [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert "amount" not in deals_keys

    fixed = create_draft(
        client,
        [
            {"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"},
            {"op": "add_field", "slug": "clients", "key": "phone", "label": "Телефон", "type": "phone"},
        ],
    )
    assert apply_draft(client, fixed["id"]).status_code == 200
    assert "amount" in [field["key"] for field in collection_schema(client, "deals")["fields"]]
    assert "phone" in [field["key"] for field in collection_schema(client, "clients")["fields"]]


def test_multi_collection_draft_applies_when_untouched_collection_version_differs(client):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    other = create_draft(
        client,
        [{"op": "add_field", "slug": "clients", "key": "email", "label": "Email", "type": "text"}],
    )
    assert apply_draft(client, other["id"]).status_code == 200

    draft = create_draft(
        client,
        [
            {"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"},
            {"op": "update_collection", "slug": "clients", "name": "Клиенты 2"},
        ],
    )
    assert draft["base_versions"] == {"clients": 2, "deals": 1}
    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    assert collection_schema(client, "clients")["name"] == "Клиенты 2"
