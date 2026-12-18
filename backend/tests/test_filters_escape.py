from __future__ import annotations

from helpers import agent_headers, insert_record, list_records, make_collection

FIELDS = [{"key": "title", "label": "Название", "type": "text"}]


def _prepare(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    for title in [
        "100% скидка",
        "1000 скидка",
        "a_b",
        "axb",
        "back\\slash",
        "backslash",
    ]:
        assert insert_record(client, "deals", {"title": title}).status_code == 201


def _titles(client, **params: str) -> list[str]:
    listing = list_records(client, "deals", params=params)
    return [item["data"]["title"] for item in listing["items"]]


def test_contains_treats_like_wildcards_as_literals(client):
    _prepare(client)
    assert _titles(client, filter="title:contains:%") == ["100% скидка"]
    assert _titles(client, filter="title:contains:_") == ["a_b"]
    assert _titles(client, filter="title:contains:\\") == ["back\\slash"]
    assert _titles(client, filter="title:contains:100%") == ["100% скидка"]
    assert _titles(client, filter="title:contains:a_b") == ["a_b"]


def test_search_treats_like_wildcards_as_literals(client):
    _prepare(client)
    assert _titles(client, q="100%") == ["100% скидка"]
    assert _titles(client, q="a_b") == ["a_b"]


def test_system_filter_and_sort_are_allowed_by_whitelist(client):
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    first = insert_record(client, "deals", {"title": "Первая"}).json()
    second = insert_record(client, "deals", {"title": "Вторая"}).json()
    filtered = list_records(
        client,
        "deals",
        params={"filter": f"id:eq:{first['id']}"},
    )
    assert [item["id"] for item in filtered["items"]] == [first["id"]]
    sorted_rows = list_records(client, "deals", params={"sort": "-created_at"})
    assert [item["id"] for item in sorted_rows["items"]] == [second["id"], first["id"]]
    by_date = list_records(
        client,
        "deals",
        params={"filter": f"created_at:lte:{second['created_at']}"},
    )
    assert by_date["total"] == 2


def test_system_filter_rejects_contains_and_bad_dates(client):
    _prepare(client)
    bad = client.get(
        "/api/collections/deals/records",
        params={"filter": "id:contains:1"},
        headers=agent_headers(),
    )
    assert bad.status_code == 422
    bad_date = client.get(
        "/api/collections/deals/records",
        params={"filter": "created_at:gte:not-a-date"},
        headers=agent_headers(),
    )
    assert bad_date.status_code == 422
