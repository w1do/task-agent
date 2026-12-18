from __future__ import annotations

from helpers import (
    agent_headers,
    insert_record,
    list_records,
    login,
    make_collection,
)

FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {
        "key": "status",
        "label": "Статус",
        "type": "status",
        "config": {
            "options": [
                {"value": "new", "label": "Новый", "color": "blue"},
                {"value": "won", "label": "Успешно", "color": "green"},
                {"value": "lost", "label": "Отказ", "color": "red"},
            ],
        },
    },
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def _prepare(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    rows = [
        {"title": "Альфа", "status": "new", "amount": 10},
        {"title": "Альфа два", "status": "new", "amount": 30},
        {"title": "Бета", "status": "won", "amount": 20},
        {"title": "Гамма", "amount": 5},
    ]
    for row in rows:
        assert insert_record(client, "deals", row).status_code == 201


def _board(client, **params):
    query = {"group_by": "status", **params}
    return client.get(
        "/api/collections/deals/board",
        params=query,
        headers=agent_headers(),
    )


def test_board_groups_records_with_counts_and_options(client):
    _prepare(client)
    response = _board(client)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["collection"] == "deals"
    assert payload["group_by"] == "status"
    assert payload["field"]["key"] == "status"
    assert payload["field"]["ui_schema"]["widget"] == "select"
    assert payload["total"] == 4
    columns = {column["value"]: column for column in payload["columns"]}
    assert set(columns) == {"new", "won", "lost", None}
    assert columns["new"]["count"] == 2
    assert columns["new"]["label"] == "Новый"
    assert columns["new"]["color"] == "blue"
    assert [item["data"]["title"] for item in columns["new"]["items"]] == [
        "Альфа",
        "Альфа два",
    ]
    assert columns["won"]["count"] == 1
    assert columns["lost"]["count"] == 0
    assert columns["lost"]["items"] == []
    assert columns[None]["count"] == 1
    assert columns[None]["items"][0]["data"]["title"] == "Гамма"


def test_board_paginates_inside_column_with_cursor(client):
    _prepare(client)
    first = _board(client, column="new", limit=1)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert [column["value"] for column in payload["columns"]] == ["new"]
    column = payload["columns"][0]
    assert column["count"] == 2
    assert [item["data"]["title"] for item in column["items"]] == ["Альфа"]
    assert column["next_cursor"]
    second = _board(
        client,
        column="new",
        cursor=column["next_cursor"],
        limit=1,
    )
    assert second.status_code == 200, second.text
    next_column = second.json()["columns"][0]
    assert [item["data"]["title"] for item in next_column["items"]] == ["Альфа два"]
    assert next_column["next_cursor"] is None
    without_column = _board(client, cursor=column["next_cursor"])
    assert without_column.status_code == 422
    assert without_column.json()["error"]["code"] == "VALIDATION_ERROR"


def test_board_applies_filters_search_and_sort(client):
    _prepare(client)
    filtered = client.get(
        "/api/collections/deals/board",
        params=[
            ("group_by", "status"),
            ("filter", "amount:gte:20"),
        ],
        headers=agent_headers(),
    )
    assert filtered.status_code == 200, filtered.text
    columns = {column["value"]: column for column in filtered.json()["columns"]}
    assert columns["new"]["count"] == 1
    assert columns["won"]["count"] == 1
    assert columns["lost"]["count"] == 0
    assert columns["new"]["items"][0]["data"]["title"] == "Альфа два"
    searched = _board(client, q="Альфа")
    search_columns = {column["value"]: column for column in searched.json()["columns"]}
    assert search_columns["new"]["count"] == 2
    assert search_columns["won"]["count"] == 0
    sorted_response = _board(client, sort="-amount", limit=10)
    sorted_columns = {
        column["value"]: column for column in sorted_response.json()["columns"]
    }
    assert [item["data"]["amount"] for item in sorted_columns["new"]["items"]] == [30, 10]


def test_board_respects_row_level_and_hidden_fields(client, admin_headers):
    _prepare(client)
    manager = client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "manager-pass"},
        headers=admin_headers,
    ).json()
    assert client.put(
        f"/api/users/{manager['id']}/permissions",
        json={
            "collection": "deals",
            "can_read": True,
            "can_write": True,
            "field_read_deny": ["amount"],
            "field_write_deny": ["amount"],
            "row_rules": [{"field": "owner", "op": "eq", "value": "{{user.email}}"}],
        },
        headers=admin_headers,
    ).status_code == 200
    manager_headers = login(client, "manager@example.com", "manager-pass")
    assert client.post(
        "/api/collections/deals/records",
        json={"title": "Своя", "status": "new"},
        headers=manager_headers,
    ).status_code == 201
    response = client.get(
        "/api/collections/deals/board",
        params={"group_by": "status"},
        headers=manager_headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 1
    columns = {column["value"]: column for column in payload["columns"]}
    assert columns["new"]["count"] == 1
    assert columns["won"]["count"] == 0
    assert columns["new"]["items"][0]["data"] == {"title": "Своя", "status": "new"}
    assert "amount" not in columns["new"]["items"][0]["data"]
    hidden_group = client.get(
        "/api/collections/deals/board",
        params={"group_by": "amount"},
        headers=manager_headers,
    )
    assert hidden_group.status_code == 422
    assert hidden_group.json()["error"]["details"]["code"] == "field_forbidden"
    hidden_filter = client.get(
        "/api/collections/deals/board",
        params={"group_by": "status", "filter": "amount:gte:1"},
        headers=manager_headers,
    )
    assert hidden_filter.status_code == 422
    assert hidden_filter.json()["error"]["details"]["code"] == "field_forbidden"
    assert list_records(client, "deals")["total"] == 5


def test_board_validates_group_field_and_column(client):
    _prepare(client)
    missing = client.get(
        "/api/collections/deals/board",
        headers=agent_headers(),
    )
    assert missing.status_code == 422
    unknown = _board(client, group_by="missing")
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "VALIDATION_ERROR"
    not_groupable = _board(client, group_by="title")
    assert not_groupable.status_code == 422
    assert not_groupable.json()["error"]["details"]["code"] == "not_groupable"
    unknown_column = _board(client, column="missing")
    assert unknown_column.status_code == 422
    assert unknown_column.json()["error"]["code"] == "VALIDATION_ERROR"
