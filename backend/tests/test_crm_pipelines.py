from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _pipeline(client: TestClient, name: str = "Основная воронка") -> dict:
    payload = client.get("/api/crm/pipelines", headers=HEADERS).json()
    return next(item for item in payload["items"] if item["name"] == name)


def test_default_pipeline_has_stages_order_kind_probability(client: TestClient) -> None:
    payload = client.get("/api/crm/pipelines", headers=HEADERS).json()
    assert payload["total"] == 1
    pipeline = payload["items"][0]
    assert pipeline["is_default"] is True
    assert pipeline["name"] == "Основная воронка"
    stages = pipeline["stages"]
    assert [stage["name"] for stage in stages] == ["Новая", "В работе", "Оплачена", "Проиграна"]
    assert [stage["order"] for stage in stages] == [0, 1, 2, 3]
    assert [stage["kind"] for stage in stages] == ["open", "open", "won", "lost"]
    assert [stage["probability"] for stage in stages] == [10, 50, 100, 0]


def test_allowed_and_forbidden_stage_transitions_and_history(client: TestClient) -> None:
    pipeline = _pipeline(client)
    stages = pipeline["stages"]
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "pipeline_id": pipeline["id"]},
        headers=HEADERS,
    ).json()
    forbidden = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[2]["id"]},
        headers=HEADERS,
    )
    assert forbidden.status_code == 409
    assert forbidden.json()["error"]["code"] == "INVALID_STAGE_TRANSITION"
    assert client.get(f"/api/crm/deals/{deal['id']}", headers=HEADERS).json()["stage_id"] == stages[0]["id"]
    allowed = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["stage_id"] == stages[1]["id"]
    history = client.get(
        f"/api/crm/deals/{deal['id']}/stage-history",
        headers=HEADERS,
    ).json()
    assert history["total"] == 2
    latest = history["items"][0]
    assert latest["from_stage_id"] == stages[0]["id"]
    assert latest["to_stage_id"] == stages[1]["id"]
    assert latest["from_stage_name"] == "Новая"
    assert latest["to_stage_name"] == "В работе"
    assert latest["duration_seconds"] is not None
    assert latest["changed_by"] == "agent"
    timeline = client.get(f"/api/crm/timeline/deal/{deal['id']}", headers=HEADERS).json()
    events = [item["data"].get("event") for item in timeline["items"]]
    assert "deal.created" in events
    assert "deal.stage_changed" in events
    stage_event = next(
        item for item in timeline["items"] if item["data"].get("event") == "deal.stage_changed"
    )
    assert "В работе" in stage_event["title"]


def test_custom_pipeline_transitions_required_fields_and_lost_reason(client: TestClient) -> None:
    created = client.post(
        "/api/crm/pipelines",
        json={
            "name": "Своя",
            "stages": [
                {"name": "Лид", "kind": "open", "probability": 5},
                {"name": "Договор", "kind": "open", "probability": 60, "required_fields": ["amount_minor"]},
                {"name": "Успех", "kind": "won", "probability": 100},
                {"name": "Провал", "kind": "lost", "probability": 0},
            ],
        },
        headers=HEADERS,
    )
    assert created.status_code == 201, created.text
    pipeline = created.json()
    stages = pipeline["stages"]
    updated = client.patch(
        f"/api/crm/pipelines/{pipeline['id']}",
        json={
            "transitions": [
                {"from": stages[0]["id"], "to": stages[1]["id"]},
                {"from": stages[1]["id"], "to": stages[2]["id"]},
                {"from": stages[1]["id"], "to": stages[3]["id"]},
            ],
            "auto_transitions": False,
        },
        headers=HEADERS,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["transitions"] == [
        {"from_stage_id": stages[0]["id"], "to_stage_id": stages[1]["id"]},
        {"from_stage_id": stages[1]["id"], "to_stage_id": stages[2]["id"]},
        {"from_stage_id": stages[1]["id"], "to_stage_id": stages[3]["id"]},
    ]
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "pipeline_id": pipeline["id"]},
        headers=HEADERS,
    ).json()
    assert deal["stage_id"] == stages[0]["id"]
    forbidden = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[2]["id"]},
        headers=HEADERS,
    )
    assert forbidden.status_code == 409
    assert forbidden.json()["error"]["code"] == "INVALID_STAGE_TRANSITION"
    missing = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "STAGE_REQUIRED_FIELDS"
    client.patch(
        f"/api/crm/deals/{deal['id']}",
        json={"amount_minor": 7000},
        headers=HEADERS,
    )
    assert client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    ).status_code == 200
    lost = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[3]["id"]},
        headers=HEADERS,
    )
    assert lost.status_code == 422
    assert lost.json()["error"]["code"] == "LOST_REASON_REQUIRED"
    lost = client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[3]["id"], "lost_reason": "Нет бюджета"},
        headers=HEADERS,
    )
    assert lost.status_code == 200
    assert lost.json()["status"] == "lost"
    assert lost.json()["lost_at"] is not None
    assert lost.json()["lost_reason"] == "Нет бюджета"


def test_stage_crud_pipeline_update_delete_and_guard(client: TestClient, admin_headers) -> None:
    pipeline = client.post(
        "/api/crm/pipelines",
        json={
            "name": "Временная",
            "stages": [{"name": "Старт", "kind": "open", "probability": 10}],
        },
        headers=HEADERS,
    ).json()
    stage = client.post(
        f"/api/crm/pipelines/{pipeline['id']}/stages",
        json={"name": "Финиш", "kind": "won", "probability": 100, "order": 5},
        headers=HEADERS,
    )
    assert stage.status_code == 201, stage.text
    stage_id = stage.json()["id"]
    changed = client.patch(
        f"/api/crm/pipelines/{pipeline['id']}/stages/{stage_id}",
        json={"name": "Закрыто", "probability": 90, "order": 2},
        headers=HEADERS,
    )
    assert changed.status_code == 200
    assert changed.json()["name"] == "Закрыто"
    renamed = client.patch(
        f"/api/crm/pipelines/{pipeline['id']}",
        json={"name": "Временная 2"},
        headers=HEADERS,
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Временная 2"
    deal = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "pipeline_id": pipeline["id"]},
        headers=HEADERS,
    ).json()
    blocked = client.delete(f"/api/crm/pipelines/{pipeline['id']}", headers=HEADERS)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "RECORD_IN_USE"
    extra = client.post(
        f"/api/crm/pipelines/{pipeline['id']}/stages",
        json={"name": "Лишняя", "kind": "open", "probability": 1, "order": 9},
        headers=HEADERS,
    ).json()
    deleted_stage = client.delete(
        f"/api/crm/pipelines/{pipeline['id']}/stages/{extra['id']}",
        headers=HEADERS,
    )
    assert deleted_stage.status_code == 204
    client.delete(f"/api/crm/deals/{deal['id']}", headers=HEADERS)
    deleted_pipeline = client.delete(f"/api/crm/pipelines/{pipeline['id']}", headers=HEADERS)
    assert deleted_pipeline.status_code == 204
    active = client.get("/api/crm/pipelines", headers=HEADERS).json()
    assert all(item["id"] != pipeline["id"] for item in active["items"])
    trash = client.get("/api/crm/pipelines", params={"trash": "true"}, headers=HEADERS).json()
    assert any(item["id"] == pipeline["id"] for item in trash["items"])
    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert {
        "crm.pipeline.create",
        "crm.pipeline.update",
        "crm.pipeline.delete",
        "crm.stage.create",
        "crm.stage.update",
        "crm.stage.delete",
    } <= operations
