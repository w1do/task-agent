from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, login, make_settings, run_async

from crm_domain.task_queue import service as queue_service

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _drain(ctx) -> int:
    processed = 0
    while processed < 20:
        result = run_async(queue_service.process_once(ctx))
        if result is None:
            break
        processed += 1
    return processed


def test_automation_trigger_condition_actions_and_runs(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="automations.db",
        task_queue_worker_enabled=False,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        created = client.post(
            "/api/crm/automations",
            json={
                "name": "Новый клиент",
                "trigger_event": "contact.created",
                "conditions": {
                    "all": [
                        {"field": "email", "op": "contains", "value": "@example.com"},
                        {"field": "name", "op": "exists"},
                    ],
                },
                "actions": [
                    {
                        "type": "notify_user",
                        "recipient": "admin@example.com",
                        "title": "Новый контакт",
                        "body": "Создан контакт",
                    },
                    {"type": "create_task", "title": "Позвонить новому клиенту", "assignee": "agent"},
                    {"type": "add_comment", "body": "Автоматически: приветствие"},
                    {"type": "update_field", "field": "position", "value": "Лид"},
                ],
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        automation = created.json()
        assert automation["trigger_event"] == "contact.created"

        contact = client.post(
            "/api/crm/contacts",
            json={"name": "Анна", "email": "anna@example.com"},
            headers=HEADERS,
        )
        assert contact.status_code == 201, contact.text
        contact_id = contact.json()["id"]
        processed = _drain(app.state.ctx)
        assert processed >= 1

        updated = client.get(f"/api/crm/contacts/{contact_id}", headers=HEADERS).json()
        assert updated["position"] == "Лид"
        tasks = client.get("/api/crm/tasks", headers=HEADERS).json()
        assert tasks["total"] == 1
        assert tasks["items"][0]["title"] == "Позвонить новому клиенту"
        timeline = client.get(f"/api/crm/timeline/contact/{contact_id}", headers=HEADERS).json()
        events = [item["data"].get("event") for item in timeline["items"]]
        assert "comment.created" in events
        notifications = client.get("/api/notifications", headers=HEADERS)
        assert notifications.status_code == 200, notifications.text
        admin_headers = login(client)
        admin_notifications = client.get("/api/notifications", headers=admin_headers).json()
        assert admin_notifications["total"] >= 1
        assert admin_notifications["items"][0]["title"] == "Новый контакт"
        notification_id = admin_notifications["items"][0]["id"]
        read = client.post(f"/api/notifications/{notification_id}/read", headers=admin_headers)
        assert read.status_code == 200
        assert read.json()["read_at"] is not None
        read_all = client.post("/api/notifications/read-all", headers=admin_headers)
        assert read_all.status_code == 200

        runs = client.get(
            f"/api/crm/automations/{automation['id']}/runs",
            headers=HEADERS,
        )
        assert runs.status_code == 200, runs.text
        items = runs.json()["items"]
        assert len(items) == 1
        assert items[0]["status"] == "success"
        assert items[0]["condition_matched"] is True
        action_types = [item["type"] for item in items[0]["result"]["actions"]]
        assert action_types == ["notify_user", "create_task", "add_comment", "update_field"]

        skipped_contact = client.post(
            "/api/crm/contacts",
            json={"name": "Борис", "email": "boris@other.ru"},
            headers=HEADERS,
        )
        assert skipped_contact.status_code == 201
        _drain(app.state.ctx)
        runs_after = client.get(
            f"/api/crm/automations/{automation['id']}/runs",
            headers=HEADERS,
        ).json()["items"]
        assert len(runs_after) == 2
        assert any(item["status"] == "skipped" for item in runs_after)

        listed = client.get("/api/crm/automations", headers=HEADERS).json()
        assert listed["total"] == 1
        fetched = client.get(f"/api/crm/automations/{automation['id']}", headers=HEADERS)
        assert fetched.status_code == 200
        patched = client.patch(
            f"/api/crm/automations/{automation['id']}",
            json={"enabled": False},
            headers=HEADERS,
        )
        assert patched.status_code == 200
        assert patched.json()["enabled"] is False
        deleted = client.delete(f"/api/crm/automations/{automation['id']}", headers=HEADERS)
        assert deleted.status_code == 200
        assert client.get("/api/crm/automations", headers=HEADERS).json()["total"] == 0


def test_automation_depth_limit_prevents_recursion(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="automations-depth.db",
        task_queue_worker_enabled=False,
        automation_max_depth=2,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        created = client.post(
            "/api/crm/automations",
            json={
                "name": "Обновление контакта",
                "trigger_event": "contact.updated",
                "conditions": {},
                "actions": [{"type": "update_field", "field": "position", "value": "Обновлён"}],
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        automation_id = created.json()["id"]
        contact = client.post("/api/crm/contacts", json={"name": "Анна"}, headers=HEADERS).json()
        updated = client.patch(
            f"/api/crm/contacts/{contact['id']}",
            json={"position": "Менеджер"},
            headers=HEADERS,
        )
        assert updated.status_code == 200
        processed = _drain(app.state.ctx)
        assert 1 <= processed <= 4
        runs = client.get(
            f"/api/crm/automations/{automation_id}/runs",
            headers=HEADERS,
        ).json()
        assert 1 <= runs["total"] <= 2
        final = client.get(f"/api/crm/contacts/{contact['id']}", headers=HEADERS).json()
        assert final["position"] == "Обновлён"


def test_automation_validation_and_webhook_action(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="automations-validation.db",
        task_queue_worker_enabled=False,
        webhook_allow_private=True,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        invalid = client.post(
            "/api/crm/automations",
            json={
                "name": "Плохое правило",
                "trigger_event": "contact.created",
                "conditions": {"all": [{"field": "name", "op": "eval", "value": "x"}]},
                "actions": [{"type": "unknown"}],
            },
            headers=HEADERS,
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
        created = client.post(
            "/api/crm/automations",
            json={
                "name": "Вебхук",
                "trigger_event": "contact.created",
                "conditions": {},
                "actions": [{"type": "send_webhook", "url": "http://127.0.0.1/automation-hook"}],
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        client.post("/api/crm/contacts", json={"name": "Анна"}, headers=HEADERS)
        _drain(app.state.ctx)
        deliveries = client.get("/api/crm/webhook-deliveries", headers=HEADERS).json()
        assert deliveries["total"] == 1
        assert deliveries["items"][0]["url"] == "http://127.0.0.1/automation-hook"
