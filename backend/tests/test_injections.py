from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    preview_draft,
    run_async,
)
from sqlalchemy import text

FIELDS = [
    {"key": "title", "label": "Название", "type": "text"},
    {"key": "amount", "label": "Сумма", "type": "number"},
]

INJECTION_VALUES = [
    "x' OR '1'='1",
    "x'; DROP TABLE records; --",
    "x\" OR 1=1 --",
    "x%) OR 1=1 --",
    "x_1' UNION SELECT 1 --",
]


def _tables(client) -> set[str]:
    ctx = client.app.state.ctx

    async def _load() -> set[str]:
        async with ctx.session_factory() as session:
            rows = (await session.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'"),
            )).scalars()
            return {str(name) for name in rows}

    return run_async(_load())


def _prepare(client) -> int:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    assert insert_record(client, "deals", {"title": "O'Reilly", "amount": 10}).status_code == 201
    assert insert_record(client, "deals", {"title": "Обычная", "amount": 20}).status_code == 201
    return list_records(client, "deals")["total"]


def test_filter_values_are_parameters_not_sql(client):
    total = _prepare(client)
    tables = _tables(client)
    for value in INJECTION_VALUES:
        response = client.get(
            "/api/collections/deals/records",
            params={"filter": f"title:eq:{value}"},
            headers=agent_headers(),
        )
        assert response.status_code == 200
        assert response.json()["total"] == 0
        contains = client.get(
            "/api/collections/deals/records",
            params={"filter": f"title:contains:{value}"},
            headers=agent_headers(),
        )
        assert contains.status_code == 200
        assert contains.json()["total"] == 0
        search = client.get(
            "/api/collections/deals/records",
            params={"q": value},
            headers=agent_headers(),
        )
        assert search.status_code == 200
        assert search.json()["total"] == 0
    assert _tables(client) == tables
    assert list_records(client, "deals")["total"] == total
    quoted = list_records(client, "deals", params={"filter": "title:eq:O'Reilly"})
    assert quoted["total"] == 1


def test_filter_keys_operators_and_sort_are_whitelisted(client):
    _prepare(client)
    bad_requests = [
        {"filter": "missing:eq:1"},
        {"filter": "title; DROP TABLE records:eq:1"},
        {"filter": "title:like:1"},
        {"filter": "password:eq:x"},
        {"sort": "missing"},
        {"sort": "title desc; DROP TABLE records"},
        {"sort": "amount); DROP TABLE records; --"},
    ]
    tables = _tables(client)
    for params in bad_requests:
        response = client.get(
            "/api/collections/deals/records",
            params=params,
            headers=agent_headers(),
        )
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert _tables(client) == tables
    assert list_records(client, "deals")["total"] == 2


def test_aggregate_inputs_are_validated(client):
    _prepare(client)
    tables = _tables(client)
    bad_requests = [
        [("metric", "sum:amount); DROP TABLE records; --")],
        [("metric", "sum:amount",), ("group_by", "title; DROP TABLE records")],
        [("metric", "count"), ("group_by", "title"), ("bucket", "day; DROP")],
        [("metric", "count"), ("filter", "missing:eq:1")],
        [("metric", "count"), ("filter", "amount:gt:10 OR 1=1")],
    ]
    for params in bad_requests:
        response = client.get(
            "/api/collections/deals/aggregate",
            params=params,
            headers=agent_headers(),
        )
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert _tables(client) == tables


def test_identifiers_in_schema_are_validated(client):
    draft = create_draft(
        client,
        [
            {
                "op": "create_collection",
                "slug": "evil",
                "name": "Опасная",
                "fields": [
                    {
                        "key": "title; DROP TABLE records",
                        "label": "Название",
                        "type": "text",
                    },
                ],
            },
        ],
    )
    assert draft["status"] == "invalid"
    assert draft["errors"]
    assert "records" in _tables(client)


def test_cursor_and_aggregation_injections_are_rejected(client):
    _prepare(client)
    tables = _tables(client)
    cursor = client.get(
        "/api/collections/deals/records",
        params={"cursor": "x' OR '1'='1"},
        headers=agent_headers(),
    )
    assert cursor.status_code == 422
    assert cursor.json()["error"]["code"] == "VALIDATION_ERROR"
    assert cursor.json()["error"]["details"]["code"] == "invalid_cursor"
    for params in (
        [("metric", "count"), ("group_by", "title; DROP TABLE records")],
        [("metric", "count"), ("bucket", "day; DROP TABLE records")],
        [("metric", "sum:amount; DROP TABLE records")],
        [("metric", "count"), ("filter", "title:contains:x' OR '1'='1")],
    ):
        response = client.get(
            "/api/collections/deals/aggregate",
            params=params,
            headers=agent_headers(),
        )
        if any(name == "filter" for name, _ in params):
            assert response.status_code == 200
            assert "error" not in response.json()
        else:
            assert response.status_code == 422, params
    assert _tables(client) == tables


def test_draft_identifier_injections_are_invalid(client):
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    bad_operations = [
        {
            "op": "create_collection",
            "slug": "evil' OR '1'='1",
            "name": "Опасная",
            "fields": [],
        },
        {
            "op": "rename_collection",
            "slug": "deals",
            "new_slug": "deals'; DROP TABLE records; --",
        },
        {
            "op": "add_field",
            "collection": "deals",
            "key": 'title" OR 1=1 --',
            "label": "Название",
            "type": "text",
        },
        {
            "op": "rename_field",
            "collection": "deals",
            "key": "title",
            "new_key": "title; DROP TABLE records",
        },
        {
            "op": "add_field",
            "collection": "deals",
            "key": "total",
            "label": "Итого",
            "type": "text",
            "config": {"computed": "title; DROP TABLE records"},
        },
        {
            "op": "add_field",
            "collection": "deals",
            "key": "search",
            "label": "Поиск",
            "type": "text",
            "config": {"indexed": "title; DROP TABLE records"},
        },
        {
            "op": "add_field",
            "collection": "deals",
            "key": "total",
            "label": "Итого",
            "type": "text",
            "config": {"computed": "__import__('os').system('id')"},
        },
    ]
    tables = _tables(client)
    for operation in bad_operations:
        draft = create_draft(client, [operation])
        errors = draft.get("errors") or []
        if not errors:
            errors = preview_draft(client, draft["id"])["preview"].get("errors") or []
        assert errors, operation
    assert _tables(client) == tables


def test_draft_metacharacters_in_names_and_defaults_are_stored_literally(client):
    payload = "'); DROP TABLE records; --"
    draft = create_draft(
        client,
        [
            {
                "op": "create_collection",
                "slug": "notes",
                "name": payload,
                "fields": [
                    {
                        "key": "title",
                        "label": payload,
                        "type": "text",
                        "config": {"default": payload},
                    },
                ],
            },
        ],
    )
    assert draft["status"] == "pending"
    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    created = insert_record(client, "notes", {})
    assert created.status_code == 201, created.text
    assert created.json()["data"]["title"] == payload
    assert "records" in _tables(client)
    schema = client.get("/api/collections/notes", headers=agent_headers())
    assert schema.status_code == 200
    assert schema.json()["name"] == payload


def test_module_and_backup_paths_reject_traversal(client, admin_headers):
    tables = _tables(client)
    responses = [
        client.post(
            "/api/modules/..%2F..%2Fetc%2Fpasswd/register",
            params={"confirm": "true"},
            headers=admin_headers,
        ),
        client.post(
            "/api/modules/..%2F..%2Fetc%2Fpasswd/trust",
            params={"confirm": "true"},
            headers=admin_headers,
        ),
        client.post(
            "/api/backups/..%2F..%2Fetc%2Fpasswd/verify",
            headers=admin_headers,
        ),
        client.post(
            "/api/backups/evil.id/verify",
            headers=admin_headers,
        ),
        client.post(
            "/api/backups/..%2F..%2Fetc%2Fpasswd/restore",
            json={"confirm": True},
            headers=admin_headers,
        ),
    ]
    for response in responses:
        assert response.status_code in {400, 404, 422}, response.text
        assert "root:" not in response.text
    assert _tables(client) == tables


def test_deep_json_and_huge_values_are_handled_safely(client):
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
    nested: dict[str, object] = {"title": "x", "amount": 1}
    for _ in range(300):
        nested = {"nested": nested}
    deep = client.post(
        "/api/collections/deals/records",
        content='{"title": ' + '[' * 400 + "]" * 400 + "}",
        headers={**agent_headers(), "Content-Type": "application/json"},
    )
    assert deep.status_code in {400, 413, 422}
    nested_record = client.post(
        "/api/collections/deals/records",
        json={"title": {"deep": nested}},
        headers=agent_headers(),
    )
    assert nested_record.status_code == 422
    huge = client.post(
        "/api/collections/deals/records",
        json={"title": "x" * 1_200_000},
        headers=agent_headers(),
    )
    assert huge.status_code == 413
    assert huge.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert list_records(client, "deals")["total"] == 0
