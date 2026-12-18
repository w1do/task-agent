from __future__ import annotations

from typing import Any

from helpers import (
    agent_headers,
    apply_draft,
    create_draft,
    insert_record,
    make_collection,
)
from sqlalchemy import event


def _schema(client) -> None:
    make_collection(
        client,
        slug="contacts",
        name="Контакты",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    make_collection(
        client,
        slug="tags",
        name="Теги",
        fields=[{"key": "name", "label": "Имя", "type": "text"}],
    )
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "phone", "label": "Телефон", "type": "text"},
        ],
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
                "key": "tags",
                "label": "Теги",
                "type": "ref_many",
                "config": {"target": "tags", "on_delete": "set_null"},
            },
            {
                "key": "company_phone",
                "label": "Телефон компании",
                "type": "lookup",
                "config": {"ref": "company", "field": "phone"},
            },
        ],
    )
    addition = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "companies",
                "key": "owner",
                "label": "Владелец",
                "type": "ref",
                "config": {"target": "contacts", "on_delete": "set_null"},
            },
            {
                "op": "add_field",
                "slug": "companies",
                "key": "deal_count",
                "label": "Число сделок",
                "type": "rollup",
                "config": {"function": "count", "ref": "company", "target": "deals"},
            },
        ],
    )
    applied = apply_draft(client, addition["id"])
    assert applied.status_code == 200, applied.text


def _count_queries(client, url: str, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    engine = client.app.state.ctx.engine.sync_engine
    statements: list[str] = []

    def _listener(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: Any,
    ) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _listener)
    try:
        response = client.get(url, params=params, headers=agent_headers())
        assert response.status_code == 200, response.text
        return len(statements), response.json()
    finally:
        event.remove(engine, "before_cursor_execute", _listener)


def test_relation_resolution_query_count_does_not_grow_with_rows(client) -> None:
    _schema(client)
    owner = insert_record(client, "contacts", {"title": "Владелец"}).json()
    tag = insert_record(client, "tags", {"name": "Тег"}).json()
    companies = []
    for index in range(3):
        companies.append(
            insert_record(
                client,
                "companies",
                {
                    "title": f"Компания {index}",
                    "phone": f"+7000000000{index}",
                    "owner": owner["id"],
                },
            ).json(),
        )
    for index in range(20):
        company = companies[index % len(companies)]
        created = insert_record(
            client,
            "deals",
            {
                "title": f"Сделка {index}",
                "amount": index,
                "company": company["id"],
                "tags": [tag["id"]],
            },
        )
        assert created.status_code == 201, created.text

    url = "/api/collections/deals/records"
    params_small = {
        "limit": 2,
        "include": ["company.owner", "tags", "company_phone"],
    }
    params_large = {
        "limit": 20,
        "include": ["company.owner", "tags", "company_phone"],
    }
    small_count, small_payload = _count_queries(client, url, params_small)
    large_count, large_payload = _count_queries(client, url, params_large)
    assert len(small_payload["items"]) == 2
    assert len(large_payload["items"]) == 20
    assert small_count == large_count
    assert large_count <= 20

    first = large_payload["items"][0]
    assert first["data"]["company_phone"] == "+70000000000"
    assert first["expanded"]["company"]["data"]["title"] == "Компания 0"
    assert first["expanded"]["company"]["data"]["deal_count"] == 7
    assert first["expanded"]["company"]["expanded"]["owner"]["data"]["title"] == "Владелец"
    assert first["expanded"]["tags"][0]["data"]["name"] == "Тег"
