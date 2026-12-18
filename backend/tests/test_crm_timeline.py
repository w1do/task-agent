from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _contact(client: TestClient, **payload) -> dict:
    response = client.post(
        "/api/crm/contacts",
        json={"name": "Контакт", **payload},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _deal(client: TestClient, **payload) -> dict:
    response = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", **payload},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_automatic_activities_on_contact_deal_stage_and_task(client: TestClient) -> None:
    contact = _contact(client)
    client.patch(
        f"/api/crm/contacts/{contact['id']}",
        json={"email": "new@example.com"},
        headers=HEADERS,
    )
    contact_timeline = client.get(f"/api/crm/timeline/contact/{contact['id']}", headers=HEADERS).json()
    events = [item["data"].get("event") for item in contact_timeline["items"]]
    assert events == ["contact.created", "contact.updated"]

    pipeline = client.get("/api/crm/pipelines", headers=HEADERS).json()["items"][0]
    stages = pipeline["stages"]
    deal = _deal(client, contact_id=contact["id"])
    client.post(
        f"/api/crm/deals/{deal['id']}/stage",
        json={"stage_id": stages[1]["id"]},
        headers=HEADERS,
    )
    client.post(
        "/api/crm/tasks",
        json={"title": "Задача по сделке", "deal_id": deal["id"], "assignee": "agent"},
        headers=HEADERS,
    )
    deal_timeline = client.get(f"/api/crm/timeline/deal/{deal['id']}", headers=HEADERS).json()
    events = [item["data"].get("event") for item in deal_timeline["items"]]
    assert events[0] == "deal.created"
    assert "deal.stage_changed" in events
    assert "task.created" in events
    assert all(
        deal_timeline["items"][index]["id"] < deal_timeline["items"][index + 1]["id"]
        for index in range(len(deal_timeline["items"]) - 1)
    )


def test_add_activity_and_comments_with_mentions_and_notifications(
    client: TestClient,
    admin_headers,
) -> None:
    user = client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "password123"},
        headers=admin_headers,
    )
    assert user.status_code == 201, user.text
    user_id = user.json()["id"]
    deal = _deal(client)
    activity = client.post(
        f"/api/crm/timeline/deal/{deal['id']}/activities",
        json={
            "kind": "call",
            "title": "Звонок",
            "body": "Обсудили договор",
            "data": {"duration_minutes": 15},
        },
        headers=HEADERS,
    )
    assert activity.status_code == 201, activity.text
    assert activity.json()["kind"] == "call"
    assert activity.json()["actor_id"] == "agent"

    comment = client.post(
        f"/api/crm/timeline/deal/{deal['id']}/comments",
        json={"body": "Передай менеджеру @manager@example.com пожалуйста"},
        headers=HEADERS,
    )
    assert comment.status_code == 201, comment.text
    payload = comment.json()
    assert payload["mentions"][0]["identifier"] == "manager@example.com"
    assert payload["mentions"][0]["user_id"] == user_id

    comments = client.get(
        f"/api/crm/timeline/deal/{deal['id']}/comments",
        headers=HEADERS,
    ).json()
    assert comments["total"] == 1
    assert comments["items"][0]["body"].startswith("Передай менеджеру")

    feed = client.get(f"/api/crm/timeline/deal/{deal['id']}", headers=HEADERS).json()
    kinds = [item["kind"] for item in feed["items"]]
    assert "call" in kinds
    assert "comment" in kinds

    notifications = client.get(
        "/api/crm/notifications",
        params={"recipient": "manager@example.com"},
        headers=HEADERS,
    ).json()
    assert notifications["total"] == 1
    notification = notifications["items"][0]
    assert notification["kind"] == "mention"
    assert notification["user_id"] == user_id
    assert notification["read_at"] is None
    unread = client.get(
        "/api/crm/notifications",
        params={"recipient": "manager@example.com", "unread": "true"},
        headers=HEADERS,
    ).json()
    assert unread["total"] == 1
    read = client.post(
        f"/api/crm/notifications/{notification['id']}/read",
        headers=HEADERS,
    )
    assert read.status_code == 200
    assert read.json()["read_at"] is not None
    unread_after = client.get(
        "/api/crm/notifications",
        params={"recipient": "manager@example.com", "unread": "true"},
        headers=HEADERS,
    ).json()
    assert unread_after["total"] == 0
    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert {"crm.activity.create", "crm.comment.create", "crm.notification.read"} <= operations


def test_timeline_cursor_pagination_and_validation(client: TestClient) -> None:
    contact = _contact(client)
    for index in range(3):
        client.post(
            f"/api/crm/timeline/contact/{contact['id']}/activities",
            json={"kind": "note", "title": f"Заметка {index}", "body": "Текст"},
            headers=HEADERS,
        )
    first = client.get(
        f"/api/crm/timeline/contact/{contact['id']}",
        params={"limit": 2},
        headers=HEADERS,
    ).json()
    assert first["total"] == 4
    assert len(first["items"]) == 2
    assert first["next_cursor"] is not None
    second = client.get(
        f"/api/crm/timeline/contact/{contact['id']}",
        params={"limit": 2, "cursor": first["next_cursor"]},
        headers=HEADERS,
    ).json()
    assert len(second["items"]) == 2
    assert second["next_cursor"] is None
    bad_type = client.get("/api/crm/timeline/unknown/1", headers=HEADERS)
    assert bad_type.status_code == 422
    bad_kind = client.post(
        f"/api/crm/timeline/contact/{contact['id']}/activities",
        json={"kind": "system", "title": "Нельзя"},
        headers=HEADERS,
    )
    assert bad_kind.status_code == 422
    bad_comment = client.post(
        f"/api/crm/timeline/contact/{contact['id']}/comments",
        json={"body": "   "},
        headers=HEADERS,
    )
    assert bad_comment.status_code == 422
