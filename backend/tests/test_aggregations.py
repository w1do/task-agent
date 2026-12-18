from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    build_app,
    copy_field_modules,
    insert_record,
    login,
    make_collection,
    make_settings,
    write_module,
)

FIELDS = [
    {"key": "title", "label": "Название", "type": "text"},
    {"key": "status", "label": "Статус", "type": "text"},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def _aggregate(client, params: list[tuple[str, str]]) -> dict:
    response = client.get(
        "/api/collections/deals/aggregate",
        params=params,
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _prepare(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    rows = [
        {"title": "Первая", "status": "new", "amount": 10},
        {"title": "Вторая", "status": "won", "amount": 20},
        {"title": "Третья", "status": "new", "amount": 30},
        {"title": "Четвёртая", "status": "won", "amount": 40},
    ]
    for row in rows:
        assert insert_record(client, "deals", row).status_code == 201
    removed = insert_record(client, "deals", {"title": "Удалённая", "status": "new", "amount": 50})
    assert removed.status_code == 201
    assert (
        client.delete(
            f"/api/collections/deals/records/{removed.json()['id']}",
            headers=agent_headers(),
        ).status_code
        == 204
    )


def test_metrics_without_group_by_ignore_soft_deleted(client):
    _prepare(client)
    result = _aggregate(
        client,
        [
            ("metric", "count"),
            ("metric", "sum:amount"),
            ("metric", "avg:amount"),
            ("metric", "min:amount"),
            ("metric", "max:amount"),
        ],
    )
    assert result["collection"] == "deals"
    assert result["group_by"] is None
    assert result["bucket"] is None
    assert result["groups"] == []
    assert result["metrics"] == {
        "count": 4,
        "sum:amount": 100,
        "avg:amount": 25.0,
        "min:amount": 10,
        "max:amount": 40,
    }


def test_aggregate_applies_same_filters_as_list(client):
    _prepare(client)
    result = _aggregate(
        client,
        [
            ("metric", "count"),
            ("metric", "sum:amount"),
            ("filter", "status:eq:new"),
        ],
    )
    assert result["metrics"] == {"count": 2, "sum:amount": 40}

    by_query = _aggregate(
        client,
        [("metric", "count"), ("q", "Вторая")],
    )
    assert by_query["metrics"] == {"count": 1}


def test_aggregate_groups_by_field(client):
    _prepare(client)
    result = _aggregate(
        client,
        [
            ("metric", "count"),
            ("metric", "sum:amount"),
            ("group_by", "status"),
        ],
    )
    groups = {item["key"]: item["metrics"] for item in result["groups"]}
    assert groups == {
        "new": {"count": 2, "sum:amount": 40},
        "won": {"count": 2, "sum:amount": 60},
    }
    assert result["metrics"] == {"count": 4, "sum:amount": 100}


def test_aggregate_validates_metrics_fields_and_bucket(client):
    _prepare(client)
    invalid_requests = [
        [("metric", "median:amount")],
        [("metric", "sum:missing")],
        [("metric", "sum:status")],
        [("metric", "count"), ("group_by", "missing")],
        [("metric", "count"), ("group_by", "status"), ("bucket", "day")],
        [("metric", "count"), ("bucket", "day")],
        [("metric", "count"), ("group_by", "status"), ("bucket", "week")],
    ]
    for params in invalid_requests:
        response = client.get(
            "/api/collections/deals/aggregate",
            params=params,
            headers=agent_headers(),
        )
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_aggregate_date_buckets(client, tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(
        modules,
        "date",
        manifest_extra={"value_schema": {"type": ["string", "null"], "format": "date"}},
    )
    settings = make_settings(tmp_path, modules_dir=modules, name="dates.db")
    app = build_app(settings)
    with TestClient(app) as date_client:
        make_collection(
            date_client,
            slug="events",
            name="События",
            fields=[{"key": "day", "label": "День", "type": "date"}],
        )
        for value in ["2026-01-15", "2026-01-20", "2026-02-03"]:
            assert insert_record(date_client, "events", {"day": value}).status_code == 201
        by_day = date_client.get(
            "/api/collections/events/aggregate",
            params=[
                ("metric", "count"),
                ("group_by", "day"),
                ("bucket", "day"),
            ],
            headers=agent_headers(),
        ).json()
        assert [item["key"] for item in by_day["groups"]] == [
            "2026-01-15",
            "2026-01-20",
            "2026-02-03",
        ]
        by_month = date_client.get(
            "/api/collections/events/aggregate",
            params=[
                ("metric", "count"),
                ("group_by", "day"),
                ("date_bucket", "month"),
            ],
            headers=agent_headers(),
        ).json()
        assert {item["key"]: item["metrics"]["count"] for item in by_month["groups"]} == {
            "2026-01": 2,
            "2026-02": 1,
        }


def test_aggregate_uses_batch_computation_for_lookup(client):
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "amount", "label": "Сумма", "type": "number"},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": "set_null"},
            },
            {
                "key": "company_title",
                "label": "Компания",
                "type": "lookup",
                "config": {"ref": "company", "field": "title"},
            },
        ],
    )
    first = insert_record(client, "companies", {"title": "Альфа"}).json()
    second = insert_record(client, "companies", {"title": "Бета"}).json()
    insert_record(client, "deals", {"title": "1", "amount": 10, "company": first["id"]})
    insert_record(client, "deals", {"title": "2", "amount": 20, "company": first["id"]})
    insert_record(client, "deals", {"title": "3", "amount": 30, "company": second["id"]})
    response = client.get(
        "/api/collections/deals/aggregate",
        params=[
            ("metric", "count"),
            ("group_by", "company_title"),
        ],
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    groups = {item["key"]: item["metrics"]["count"] for item in response.json()["groups"]}
    assert groups == {"Альфа": 2, "Бета": 1}


def test_aggregate_requires_read_permission(client, admin_headers):
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    client.post(
        "/api/users",
        json={"email": "viewer@example.com", "password": "viewer-pass"},
        headers=admin_headers,
    )
    user_headers = login(client, "viewer@example.com", "viewer-pass")
    forbidden = client.get(
        "/api/collections/deals/aggregate",
        params={"metric": "count"},
        headers=user_headers,
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"
