from __future__ import annotations

from helpers import agent_headers, insert_record, list_records, make_collection

DEAL_FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {
        "key": "phone",
        "label": "Телефон",
        "type": "phone",
        "config": {"default_country_code": "7"},
    },
    {
        "key": "status",
        "label": "Статус",
        "type": "status",
        "config": {
            "options": [
                {"value": "new", "label": "Новый"},
                {"value": "won", "label": "Успешно"},
            ],
        },
    },
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def _prepare(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=DEAL_FIELDS)


def test_invalid_record_returns_422_and_is_not_saved(client):
    _prepare(client)
    response = insert_record(
        client,
        "deals",
        {"phone": "12", "status": "unknown", "amount": "не число", "extra": "x"},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "title" in error["details"]["fields"]
    assert "phone" in error["details"]["fields"]
    assert "status" in error["details"]["fields"]
    assert "amount" in error["details"]["fields"]
    assert list_records(client, "deals")["total"] == 0


def test_record_roundtrip_normalizes_values(client):
    _prepare(client)
    response = insert_record(
        client,
        "deals",
        {
            "title": "Сделка А",
            "phone": "8 (999) 123-45-67",
            "status": "new",
            "amount": "1 234,50",
        },
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["data"]["phone"] == "+79991234567"
    assert record["data"]["amount"] == 1234.5
    assert record["created_by"] == "agent"

    fetched = client.get(
        f"/api/collections/deals/records/{record['id']}",
        headers=agent_headers(),
    ).json()
    assert fetched["data"]["title"] == "Сделка А"


def test_filters_search_sorting_and_pagination(client):
    _prepare(client)
    rows = [
        {"title": "Сделка Первая", "status": "new", "amount": 100},
        {"title": "Сделка Вторая", "status": "won", "amount": 250.5},
        {"title": "Заказ Третий", "status": "new", "amount": 50},
    ]
    for row in rows:
        assert insert_record(client, "deals", row).status_code == 201

    assert list_records(client, "deals", params={"filter": "status:eq:new"})["total"] == 2
    assert list_records(client, "deals", params={"filter": "status:ne:new"})["total"] == 1
    assert list_records(client, "deals", params={"filter": "title:contains:сделка"})["total"] == 2
    assert list_records(client, "deals", params={"filter": "amount:gt:100"})["total"] == 1
    assert list_records(client, "deals", params={"filter": "amount:lt:100"})["total"] == 1
    assert list_records(client, "deals", params={"filter": "amount:gte:100"})["total"] == 2

    search = list_records(client, "deals", params={"q": "заказ"})
    assert search["total"] == 1
    assert search["items"][0]["data"]["title"] == "Заказ Третий"
    assert list_records(client, "deals", params={"q": "СДЕЛКА"})["total"] == 2

    ascending = list_records(client, "deals", params={"sort": "amount", "limit": 2})
    assert [item["data"]["amount"] for item in ascending["items"]] == [50, 100]
    assert ascending["total"] == 3
    assert ascending["limit"] == 2

    descending = list_records(client, "deals", params={"sort": "-amount", "limit": 1, "offset": 1})
    assert [item["data"]["amount"] for item in descending["items"]] == [100]
    assert descending["offset"] == 1

    bad_filter = client.get(
        "/api/collections/deals/records",
        params={"filter": "unknown:eq:x"},
        headers=agent_headers(),
    )
    assert bad_filter.status_code == 422
    assert bad_filter.json()["error"]["code"] == "VALIDATION_ERROR"


def test_patch_put_and_delete_record(client):
    _prepare(client)
    created = insert_record(client, "deals", {"title": "Сделка", "amount": 10}).json()
    record_url = f"/api/collections/deals/records/{created['id']}"

    patched = client.patch(record_url, json={"amount": 20}, headers=agent_headers())
    assert patched.status_code == 200
    assert patched.json()["data"] == {"title": "Сделка", "amount": 20}

    invalid = client.patch(record_url, json={"amount": "abc"}, headers=agent_headers())
    assert invalid.status_code == 422
    assert list_records(client, "deals")["items"][0]["data"]["amount"] == 20

    replaced = client.put(record_url, json={"title": "Новая"}, headers=agent_headers())
    assert replaced.status_code == 200
    assert replaced.json()["data"] == {"title": "Новая"}

    deleted = client.delete(record_url, headers=agent_headers())
    assert deleted.status_code == 204
    assert list_records(client, "deals")["total"] == 0
    missing = client.get(record_url, headers=agent_headers())
    assert missing.status_code == 404


def test_patch_with_invalid_value_keeps_existing_data(client):
    _prepare(client)
    created = insert_record(client, "deals", {"title": "Сделка", "amount": 20}).json()
    record_url = f"/api/collections/deals/records/{created['id']}"

    invalid = client.patch(
        record_url,
        json={"title": "Новое название", "amount": "не число"},
        headers=agent_headers(),
    )
    assert invalid.status_code == 422
    error = invalid.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "amount" in error["details"]["fields"]
    assert list_records(client, "deals")["items"][0]["data"] == {
        "title": "Сделка",
        "amount": 20,
    }

    unknown = client.patch(
        record_url,
        json={"unknown": "x"},
        headers=agent_headers(),
    )
    assert unknown.status_code == 422
    error = unknown.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["fields"]["unknown"] == "неизвестное поле"
    assert list_records(client, "deals")["items"][0]["data"] == {
        "title": "Сделка",
        "amount": 20,
    }

    valid = client.patch(record_url, json={"amount": 30}, headers=agent_headers())
    assert valid.status_code == 200
    assert valid.json()["data"] == {"title": "Сделка", "amount": 30}
