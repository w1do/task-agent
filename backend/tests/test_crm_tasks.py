from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

from crm_domain.task_queue import service as queue_service

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _contact(client: TestClient) -> int:
    response = client.post("/api/crm/contacts", json={"name": "Клиент"}, headers=HEADERS)
    assert response.status_code == 201
    return int(response.json()["id"])


def _deal(client: TestClient) -> int:
    response = client.post("/api/crm/deals", json={"title": "Сделка"}, headers=HEADERS)
    assert response.status_code == 201
    return int(response.json()["id"])


def test_task_crud_links_and_audit(client: TestClient, admin_headers) -> None:
    contact_id = _contact(client)
    deal_id = _deal(client)
    created = client.post(
        "/api/crm/tasks",
        json={
            "title": "Позвонить клиенту",
            "description": "Обсудить условия",
            "contact_id": contact_id,
            "deal_id": deal_id,
            "assignee": "agent",
            "priority": "high",
            "due_at": "2030-01-01T10:00:00Z",
        },
        headers=HEADERS,
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["contact_id"] == contact_id
    assert task["deal_id"] == deal_id
    assert task["priority"] == "high"
    assert task["status"] == "open"
    assert task["due_at"] == "2030-01-01T10:00:00"

    fetched = client.get(f"/api/crm/tasks/{task['id']}", headers=HEADERS)
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Позвонить клиенту"

    updated = client.patch(
        f"/api/crm/tasks/{task['id']}",
        json={"priority": "low", "description": "Уточнить"},
        headers=HEADERS,
    )
    assert updated.status_code == 200
    assert updated.json()["priority"] == "low"

    done = client.patch(
        f"/api/crm/tasks/{task['id']}",
        json={"status": "done"},
        headers=HEADERS,
    )
    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert done.json()["completed_at"] is not None

    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert {"crm.task.create", "crm.task.update"} <= operations
    timeline = client.get(f"/api/crm/timeline/deal/{deal_id}", headers=HEADERS).json()
    events = [item["data"].get("event") for item in timeline["items"]]
    assert "task.created" in events
    assert "task.completed" in events


def test_task_views_mine_overdue_today_and_soft_delete(client: TestClient) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    yesterday = (now - timedelta(days=1)).isoformat()
    today = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
    future = (now + timedelta(days=2)).isoformat()
    overdue = client.post(
        "/api/crm/tasks",
        json={"title": "Просрочена", "assignee": "agent", "due_at": yesterday},
        headers=HEADERS,
    ).json()
    today_task = client.post(
        "/api/crm/tasks",
        json={"title": "Сегодня", "assignee": "agent", "due_at": today},
        headers=HEADERS,
    ).json()
    other = client.post(
        "/api/crm/tasks",
        json={"title": "Чужая", "assignee": "other@example.com", "due_at": future},
        headers=HEADERS,
    ).json()

    mine = client.get("/api/crm/tasks", params={"view": "mine"}, headers=HEADERS).json()
    assert {item["id"] for item in mine["items"]} == {overdue["id"], today_task["id"]}
    overdue_list = client.get("/api/crm/tasks", params={"view": "overdue"}, headers=HEADERS).json()
    assert {item["id"] for item in overdue_list["items"]} == {overdue["id"]}
    today_list = client.get("/api/crm/tasks", params={"view": "today"}, headers=HEADERS).json()
    assert {item["id"] for item in today_list["items"]} == {today_task["id"]}
    other_list = client.get(
        "/api/crm/tasks",
        params={"assignee": "other@example.com"},
        headers=HEADERS,
    ).json()
    assert [item["id"] for item in other_list["items"]] == [other["id"]]

    assert client.delete(f"/api/crm/tasks/{overdue['id']}", headers=HEADERS).status_code == 204
    assert client.get("/api/crm/tasks", headers=HEADERS).json()["total"] == 2
    trash = client.get("/api/crm/tasks", params={"trash": "true"}, headers=HEADERS).json()
    assert [item["id"] for item in trash["items"]] == [overdue["id"]]
    restored = client.post(f"/api/crm/tasks/{overdue['id']}/restore", headers=HEADERS)
    assert restored.status_code == 200
    assert client.get("/api/crm/tasks", headers=HEADERS).json()["total"] == 3


def test_task_reminder_enqueues_job_and_fires_notification(tmp_path) -> None:
    from helpers import build_app, make_settings

    settings = make_settings(
        tmp_path,
        name="tasks-reminder.db",
        task_queue_worker_enabled=False,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        past = (datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)).isoformat()
        created = client.post(
            "/api/crm/tasks",
            json={
                "title": "Напомнить о встрече",
                "assignee": "admin@example.com",
                "due_at": past,
                "remind_at": past,
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        task = created.json()
        assert len(task["reminders"]) == 1
        reminder = task["reminders"][0]
        assert reminder["status"] == "pending"
        assert reminder["channel"] == "in_app"
        assert reminder["recipient"] == "admin@example.com"
        jobs = client.get("/api/jobs", headers=HEADERS).json()
        assert jobs["stats"]["queued"] == 1
        reminders = client.get(
            "/api/crm/reminders",
            params={"task_id": task["id"]},
            headers=HEADERS,
        ).json()
        assert reminders["total"] == 1

        ctx = app.state.ctx
        processed = asyncio.run(queue_service.process_once(ctx))
        assert processed is not None
        assert processed["status"] == "succeeded"
        fired = client.get(f"/api/crm/tasks/{task['id']}", headers=HEADERS).json()
        assert fired["reminders"][0]["status"] == "sent"
        assert fired["reminders"][0]["sent_at"] is not None
        notifications = client.get(
            "/api/crm/notifications",
            params={"recipient": "admin@example.com"},
            headers=HEADERS,
        ).json()
        assert notifications["total"] == 1
        assert notifications["items"][0]["kind"] == "task_reminder"
        assert notifications["items"][0]["entity_type"] == "task"
        assert notifications["items"][0]["entity_id"] == task["id"]


def test_task_done_cancels_reminder_and_reminder_endpoints(tmp_path) -> None:
    from helpers import build_app, make_settings

    settings = make_settings(tmp_path, name="tasks-cancel.db", task_queue_worker_enabled=False)
    app = build_app(settings)
    with TestClient(app) as client:
        future = (datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1)).isoformat()
        task = client.post(
            "/api/crm/tasks",
            json={"title": "Задача", "assignee": "agent", "remind_at": future},
            headers=HEADERS,
        ).json()
        assert task["reminders"][0]["status"] == "pending"
        done = client.patch(
            f"/api/crm/tasks/{task['id']}",
            json={"status": "done"},
            headers=HEADERS,
        ).json()
        assert done["reminders"][0]["status"] == "cancelled"
        created_reminder = client.post(
            "/api/crm/reminders",
            json={"task_id": task["id"], "remind_at": future, "channel": "in_app"},
            headers=HEADERS,
        )
        assert created_reminder.status_code == 201, created_reminder.text
        reminder_id = created_reminder.json()["id"]
        listed = client.get("/api/crm/reminders", headers=HEADERS).json()
        assert listed["total"] == 2
        deleted = client.delete(f"/api/crm/reminders/{reminder_id}", headers=HEADERS)
        assert deleted.status_code == 204
        after = client.get("/api/crm/reminders", headers=HEADERS).json()
        cancelled = next(item for item in after["items"] if item["id"] == reminder_id)
        assert cancelled["status"] == "cancelled"
        invalid_channel = client.post(
            "/api/crm/reminders",
            json={"task_id": task["id"], "remind_at": future, "channel": "sms"},
            headers=HEADERS,
        )
        assert invalid_channel.status_code == 422
