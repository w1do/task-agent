from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _pipeline(client: TestClient) -> dict:
    listed = client.get("/api/crm/pipelines", headers=HEADERS).json()
    pipeline_id = listed["items"][0]["id"]
    return client.get(f"/api/crm/pipelines/{pipeline_id}", headers=HEADERS).json()


def _deal(client: TestClient, **payload) -> dict:
    response = client.post(
        "/api/crm/deals",
        json={"title": "Сделка", **payload},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _change_stage(client: TestClient, deal_id: int, stage_id: int, **extra) -> dict:
    response = client.post(
        f"/api/crm/deals/{deal_id}/stage",
        json={"stage_id": stage_id, **extra},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_funnel_conversion_revenue_managers_and_overdue_tasks(client: TestClient) -> None:
    pipeline = _pipeline(client)
    stages = sorted(pipeline["stages"], key=lambda item: item["order"])
    first_stage = stages[0]
    second_stage = stages[1]
    won_stage = next(stage for stage in stages if stage["kind"] == "won")

    first = _deal(
        client,
        title="Первая",
        amount_minor=100000,
        currency="RUB",
        owner="ivan@example.com",
    )
    second = _deal(
        client,
        title="Вторая",
        amount_minor=20000,
        currency="USD",
        owner="ivan@example.com",
    )
    _deal(client, title="Третья", amount_minor=300000, currency="RUB", owner="petr@example.com")

    _change_stage(client, first["id"], second_stage["id"])
    _change_stage(client, first["id"], won_stage["id"])
    _change_stage(client, second["id"], second_stage["id"])
    _change_stage(client, second["id"], won_stage["id"])

    _change_stage(client, first["id"], won_stage["id"])

    funnel = client.get("/api/crm/reports/funnel", headers=HEADERS)
    assert funnel.status_code == 200, funnel.text
    payload = funnel.json()
    by_stage = {item["stage_id"]: item for item in payload["stages"]}
    assert by_stage[won_stage["id"]]["deal_count"] == 2
    assert by_stage[won_stage["id"]]["amount_minor"] == 120000
    assert by_stage[first_stage["id"]]["deal_count"] >= 1
    assert by_stage[won_stage["id"]]["currencies"]["RUB"]["amount_minor"] == 100000
    assert by_stage[won_stage["id"]]["currencies"]["USD"]["amount_minor"] == 20000
    assert payload["total"]["count"] == 3
    conversion = payload["conversion"]
    assert conversion
    assert all("rate" in item for item in conversion)
    assert by_stage[second_stage["id"]]["avg_duration_seconds"] >= 0

    periods = client.get(
        "/api/crm/reports/conversion",
        params={"bucket": "month"},
        headers=HEADERS,
    )
    assert periods.status_code == 200, periods.text
    assert periods.json()["items"]
    assert periods.json()["total"]["created"] == 3
    assert periods.json()["total"]["won"] == 2
    assert 0 < periods.json()["total"]["conversion"] <= 1

    revenue = client.get(
        "/api/crm/reports/revenue",
        params={"bucket": "month"},
        headers=HEADERS,
    )
    assert revenue.status_code == 200, revenue.text
    revenue_items = revenue.json()["items"]
    rub = [item for item in revenue_items if item["currency"] == "RUB"]
    usd = [item for item in revenue_items if item["currency"] == "USD"]
    assert sum(item["amount_minor"] for item in rub) == 100000
    assert sum(item["amount_minor"] for item in usd) == 20000
    totals = {item["currency"]: item for item in revenue.json()["totals"]}
    assert totals["RUB"]["amount_minor"] == 100000
    assert totals["USD"]["amount_minor"] == 20000

    managers = client.get("/api/crm/reports/managers", headers=HEADERS)
    assert managers.status_code == 200, managers.text
    by_manager = {item["owner"]: item for item in managers.json()["items"]}
    assert by_manager["ivan@example.com"]["deals"] == 2
    assert by_manager["ivan@example.com"]["won_deals"] == 2
    assert by_manager["ivan@example.com"]["won_amount_minor"] == 120000
    assert by_manager["petr@example.com"]["won_deals"] == 0

    past = (datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1)).isoformat()
    overdue = client.post(
        "/api/crm/tasks",
        json={"title": "Просроченная", "assignee": "ivan@example.com", "due_at": past},
        headers=HEADERS,
    )
    assert overdue.status_code == 201
    upcoming = client.post(
        "/api/crm/tasks",
        json={
            "title": "Будущая",
            "assignee": "ivan@example.com",
            "due_at": (datetime.now(UTC).replace(tzinfo=None) + timedelta(days=2)).isoformat(),
        },
        headers=HEADERS,
    )
    assert upcoming.status_code == 201
    overdue_report = client.get("/api/crm/reports/overdue-tasks", headers=HEADERS)
    assert overdue_report.status_code == 200, overdue_report.text
    assert overdue_report.json()["total"] == 1
    assert overdue_report.json()["items"][0]["title"] == "Просроченная"
    assert overdue_report.json()["by_assignee"][0]["assignee"] == "ivan@example.com"

    filtered = client.get(
        "/api/crm/reports/funnel",
        params={"pipeline_id": pipeline["id"], "owner": "petr@example.com"},
        headers=HEADERS,
    ).json()
    assert filtered["total"]["count"] == 1


def test_reports_require_scope_and_respect_period_filters(client: TestClient, admin_headers) -> None:
    _deal(client, title="Сделка", amount_minor=1000, currency="RUB")
    key = client.post(
        "/api/keys",
        json={"name": "reports", "scopes": ["crm:reports:read"]},
        headers=admin_headers,
    ).json()["key"]
    allowed = client.get(
        "/api/crm/reports/funnel",
        headers={"X-API-Key": key},
    )
    assert allowed.status_code == 200, allowed.text

    contacts_key = client.post(
        "/api/keys",
        json={"name": "contacts", "scopes": ["crm:contacts:read"]},
        headers=admin_headers,
    ).json()["key"]
    denied = client.get(
        "/api/crm/reports/funnel",
        headers={"X-API-Key": contacts_key},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN_SCOPE"
    assert denied.json()["error"]["details"]["required_scope"] == "crm:reports:read"

    future = (datetime.now(UTC).replace(tzinfo=None) + timedelta(days=30)).date().isoformat()
    empty = client.get(
        "/api/crm/reports/revenue",
        params={"from": future, "to": future},
        headers=HEADERS,
    ).json()
    assert empty["items"] == []
    empty_funnel = client.get(
        "/api/crm/reports/funnel",
        params={"from": future, "to": future},
        headers=HEADERS,
    ).json()
    assert empty_funnel["total"]["count"] == 0
    invalid_bucket = client.get(
        "/api/crm/reports/revenue",
        params={"bucket": "year"},
        headers=HEADERS,
    )
    assert invalid_bucket.status_code == 422
    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert operations
