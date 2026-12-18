from __future__ import annotations

from helpers import agent_headers, insert_record, make_collection


def _prepare(client) -> tuple[list[int], list[int]]:
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    deals = [
        insert_record(client, "deals", {"title": f"Кот сделкa {index}"}).json()["id"]
        for index in range(3)
    ]
    clients = [
        insert_record(client, "clients", {"title": f"Кот клиент {index}"}).json()["id"]
        for index in range(2)
    ]
    return deals, clients


def test_search_endpoint_queries_all_collections(client):
    deals, clients = _prepare(client)
    response = client.get("/api/search", params={"q": "кот"}, headers=agent_headers())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 5
    assert {item["id"] for item in payload["items"]} == {*deals, *clients}
    slugs = {item["slug"] for item in payload["collections"]}
    assert slugs == {"deals", "clients"}
    assert payload["next_cursor"] is None


def test_search_endpoint_filters_collections_and_paginates(client):
    _prepare(client)
    response = client.get(
        "/api/search",
        params={"q": "кот", "collections": ["deals"]},
        headers=agent_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 3
    assert {item["collection"] for item in payload["items"]} == {"deals"}

    collected: list[int] = []
    cursor = None
    while True:
        params = {"q": "кот", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = client.get("/api/search", params=params, headers=agent_headers())
        assert page.status_code == 200, page.text
        body = page.json()
        collected.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(collected) == 5
    assert len(set(collected)) == 5


def test_search_endpoint_rejects_invalid_and_mismatched_cursor(client):
    _prepare(client)
    bad = client.get(
        "/api/search",
        params={"q": "кот", "cursor": "broken"},
        headers=agent_headers(),
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["details"]["code"] == "invalid_cursor"

    first = client.get(
        "/api/search",
        params={"q": "кот", "limit": 2},
        headers=agent_headers(),
    ).json()
    mismatch = client.get(
        "/api/search",
        params={"q": "сделка", "limit": 2, "cursor": first["next_cursor"]},
        headers=agent_headers(),
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["details"]["code"] == "invalid_cursor"


def test_records_idempotency_header_and_bulk_atomic(client):
    make_collection(client, slug="deals", name="Сделки")
    headers = {**agent_headers(), "Idempotency-Key": "create-1"}
    first = client.post(
        "/api/collections/deals/records",
        json={"title": "Сделка"},
        headers=headers,
    )
    second = client.post(
        "/api/collections/deals/records",
        json={"title": "Сделка"},
        headers=headers,
    )
    assert first.status_code == 201, first.text
    assert second.json()["id"] == first.json()["id"]

    conflict = client.post(
        "/api/collections/deals/records",
        json={"title": "Другая"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    bulk = client.post(
        "/api/collections/deals/records/bulk-create",
        json={"records": [{"title": "A"}, {"title": ""}], "mode": "atomic"},
        headers=agent_headers(),
    )
    assert bulk.status_code == 422
    listed = client.get(
        "/api/collections/deals/records",
        headers=agent_headers(),
    ).json()
    assert listed["total"] == 1

    partial = client.post(
        "/api/collections/deals/records/bulk-create",
        json={"records": [{"title": "B"}, {"title": ""}], "mode": "partial"},
        headers=agent_headers(),
    )
    assert partial.status_code == 200, partial.text
    body = partial.json()
    assert body["succeeded"] == 1
    assert body["failed"] == 1
    assert body["results"][0]["ok"] is True
    assert body["results"][1]["error"]["code"] == "VALIDATION_ERROR"
