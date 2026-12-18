from __future__ import annotations

from helpers import agent_headers, insert_record, list_records, make_collection

FIELDS = [
    {"key": "title", "label": "Название", "type": "text"},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def _prepare(client) -> list[int]:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    ids: list[int] = []
    for title, amount in [
        ("A", 10),
        ("B", 20),
        ("C", 20),
        ("D", 20),
        ("E", 30),
    ]:
        response = insert_record(client, "deals", {"title": title, "amount": amount})
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    return ids


def _collect_with_cursor(client, *, sort: str | None = None, limit: int = 2) -> list[int]:
    params: dict[str, object] = {"limit": limit}
    if sort:
        params["sort"] = sort
    collected: list[int] = []
    cursor: str | None = None
    while True:
        page_params = dict(params)
        if cursor:
            page_params["cursor"] = cursor
        page = list_records(client, "deals", params=page_params)
        collected.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return collected


def test_cursor_pagination_walks_pages_without_duplicates(client):
    ids = _prepare(client)
    first = list_records(client, "deals", params={"limit": 2})
    assert [item["id"] for item in first["items"]] == ids[:2]
    assert first["total"] == 5
    assert first["next_cursor"]

    second = list_records(
        client,
        "deals",
        params={"limit": 2, "cursor": first["next_cursor"]},
    )
    assert [item["id"] for item in second["items"]] == ids[2:4]
    assert second["next_cursor"]
    third = list_records(
        client,
        "deals",
        params={"limit": 2, "cursor": second["next_cursor"]},
    )
    assert [item["id"] for item in third["items"]] == ids[4:]
    assert third["next_cursor"] is None

    assert _collect_with_cursor(client, limit=2) == ids


def test_cursor_pagination_sorts_by_value_and_id(client):
    ids = _prepare(client)
    descending = _collect_with_cursor(client, sort="-amount", limit=2)
    expected_desc = [ids[4], ids[1], ids[2], ids[3], ids[0]]
    assert descending == expected_desc

    ascending = _collect_with_cursor(client, sort="amount", limit=2)
    assert ascending == ids

    page = list_records(client, "deals", params={"sort": "-amount", "limit": 10})
    amounts = [item["data"]["amount"] for item in page["items"]]
    assert amounts == [30, 20, 20, 20, 10]


def test_offset_and_limit_remain_compatible(client):
    ids = _prepare(client)
    page = list_records(client, "deals", params={"limit": 2, "offset": 2})
    assert [item["id"] for item in page["items"]] == ids[2:4]
    assert page["total"] == 5
    assert page["offset"] == 2
    assert page["limit"] == 2
    assert "next_cursor" in page


def test_invalid_cursor_returns_validation_error(client):
    _prepare(client)
    for cursor in ["not-a-cursor", "a.b.c", "eyJ2IjoxfQ.invalid"]:
        response = client.get(
            "/api/collections/deals/records",
            params={"cursor": cursor, "limit": 2},
            headers=agent_headers(),
        )
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"]["code"] == "invalid_cursor"

    first = list_records(client, "deals", params={"limit": 2, "sort": "title"})
    mismatch = client.get(
        "/api/collections/deals/records",
        params={"cursor": first["next_cursor"], "limit": 2, "sort": "-title"},
        headers=agent_headers(),
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["details"]["code"] == "invalid_cursor"

    tampered = first["next_cursor"][:-1] + ("A" if first["next_cursor"][-1] != "A" else "B")
    response = client.get(
        "/api/collections/deals/records",
        params={"cursor": tampered, "limit": 2, "sort": "title"},
        headers=agent_headers(),
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["code"] == "invalid_cursor"
