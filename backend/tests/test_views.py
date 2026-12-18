from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    apply_draft,
    audit_entries,
    build_app,
    copy_field_modules,
    create_draft,
    insert_record,
    login,
    make_collection,
    make_settings,
    write_module,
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


def _deals(client) -> None:
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS)


def _create_view(client, *, headers=None, **payload):
    body = {
        "name": "Таблица",
        "kind": "table",
        "config": {},
    }
    body.update(payload)
    return client.post(
        "/api/collections/deals/views",
        json=body,
        headers=headers or agent_headers(),
    )


def test_views_crud_and_default_audit(client, admin_headers):
    _deals(client)
    created = _create_view(
        client,
        name="Активные",
        config={
            "filters": ["status:eq:new"],
            "sort": "-amount",
            "columns": ["title", "status"],
        },
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["collection"] == "deals"
    assert view["owner"] == "agent"
    assert view["shared"] is False
    assert view["is_default"] is False
    assert view["config"] == {
        "filters": ["status:eq:new"],
        "sort": "-amount",
        "columns": ["title", "status"],
    }
    view_id = view["id"]

    listed = client.get("/api/collections/deals/views", headers=agent_headers())
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == view_id

    fetched = client.get(f"/api/collections/deals/views/{view_id}", headers=agent_headers())
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Активные"

    updated = client.patch(
        f"/api/collections/deals/views/{view_id}",
        json={"name": "Новые", "config": {"columns": ["title"]}},
        headers=agent_headers(),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Новые"
    assert updated.json()["config"] == {"columns": ["title"]}

    second = _create_view(client, name="Вторая", config={"columns": ["amount"]})
    assert second.status_code == 201
    second_id = second.json()["id"]
    default = client.put(
        f"/api/collections/deals/views/{second_id}/default",
        headers=agent_headers(),
    )
    assert default.status_code == 200, default.text
    assert default.json()["is_default"] is True
    first_after = client.get(
        f"/api/collections/deals/views/{view_id}",
        headers=agent_headers(),
    ).json()
    assert first_after["is_default"] is False
    default_by_payload = client.put(
        "/api/collections/deals/views/default",
        json={"view_id": view_id},
        headers=agent_headers(),
    )
    assert default_by_payload.status_code == 200
    assert default_by_payload.json()["is_default"] is True

    deleted = client.delete(
        f"/api/collections/deals/views/{view_id}",
        headers=agent_headers(),
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert deleted.json()["id"] == view_id
    assert client.get(
        f"/api/collections/deals/views/{view_id}",
        headers=agent_headers(),
    ).status_code == 404

    operations = {
        entry["operation"]
        for entry in audit_entries(client, headers=admin_headers, actor_type="agent")
    }
    assert {"view.create", "view.update", "view.default", "view.delete"} <= operations


def test_view_visibility_and_rights(client, admin_headers):
    _deals(client)
    manager = client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "manager-pass"},
        headers=admin_headers,
    ).json()
    viewer = client.post(
        "/api/users",
        json={"email": "viewer@example.com", "password": "viewer-pass"},
        headers=admin_headers,
    ).json()
    outsider = client.post(
        "/api/users",
        json={"email": "outsider@example.com", "password": "outsider-pass"},
        headers=admin_headers,
    ).json()
    for user in (manager, viewer):
        response = client.put(
            f"/api/users/{user['id']}/permissions",
            json={"collection": "deals", "can_read": True},
            headers=admin_headers,
        )
        assert response.status_code == 200
    manager_headers = login(client, "manager@example.com", "manager-pass")
    viewer_headers = login(client, "viewer@example.com", "viewer-pass")
    outsider_headers = login(client, "outsider@example.com", "outsider-pass")

    own = _create_view(client, headers=manager_headers, name="Личное")
    assert own.status_code == 201
    own_id = own.json()["id"]
    assert own.json()["owner"] == "manager@example.com"

    shared_denied = _create_view(
        client,
        headers=manager_headers,
        name="Общее",
        shared=True,
    )
    assert shared_denied.status_code == 403
    assert shared_denied.json()["error"]["code"] == "FORBIDDEN"

    shared = _create_view(
        client,
        headers=admin_headers,
        name="Общее",
        shared=True,
        kind="cards",
        config={"card_fields": ["title", "status"]},
    )
    assert shared.status_code == 201
    shared_id = shared.json()["id"]

    listed = client.get("/api/collections/deals/views", headers=viewer_headers)
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.json()["items"]}
    assert ids == {shared_id}
    assert client.get(
        f"/api/collections/deals/views/{own_id}",
        headers=viewer_headers,
    ).status_code == 404
    assert client.get(
        f"/api/collections/deals/views/{shared_id}",
        headers=viewer_headers,
    ).status_code == 200

    assert client.patch(
        f"/api/collections/deals/views/{shared_id}",
        json={"name": "Чужое"},
        headers=manager_headers,
    ).status_code == 403
    assert client.delete(
        f"/api/collections/deals/views/{shared_id}",
        headers=manager_headers,
    ).status_code == 403
    viewer_own = _create_view(client, headers=viewer_headers, name="Своё")
    assert viewer_own.status_code == 201
    assert client.delete(
        f"/api/collections/deals/views/{own_id}",
        headers=manager_headers,
    ).status_code == 200
    assert client.get("/api/collections/deals/views", headers=outsider_headers).status_code == 403
    assert outsider["id"] > 0

    read_key = client.post(
        "/api/keys",
        json={"name": "view-reader", "scopes": ["records:read:deals", "views:read"]},
        headers=admin_headers,
    ).json()
    read_headers = {"X-API-Key": read_key["key"]}
    assert client.get("/api/collections/deals/views", headers=read_headers).status_code == 200
    forbidden_write = _create_view(client, headers=read_headers, name="Нельзя")
    assert forbidden_write.status_code == 403
    assert forbidden_write.json()["error"]["code"] == "FORBIDDEN_SCOPE"
    assert forbidden_write.json()["error"]["details"]["required_scope"] == "views:write"

    write_key = client.post(
        "/api/keys",
        json={
            "name": "view-writer",
            "scopes": ["records:read:deals", "views:read", "views:write"],
        },
        headers=admin_headers,
    ).json()
    write_headers = {"X-API-Key": write_key["key"]}
    agent_view = _create_view(client, headers=write_headers, name="Агентское")
    assert agent_view.status_code == 201
    agent_shared = _create_view(
        client,
        headers=write_headers,
        name="Общее агента",
        shared=True,
    )
    assert agent_shared.status_code == 403
    assert agent_shared.json()["error"]["code"] == "FORBIDDEN"


def test_view_config_validation(client, admin_headers):
    _deals(client)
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
            "field_read_deny": ["amount"],
        },
        headers=admin_headers,
    ).status_code == 200
    manager_headers = login(client, "manager@example.com", "manager-pass")

    bad_configs = [
        {"columns": ["missing"]},
        {"filters": ["missing:eq:x"]},
        {"filters": ["status:bad:new"]},
        {"sort": "missing"},
        {"unknown": 1},
        {"card_fields": ["missing"]},
        {"group_by": "title"},
        {"group_by": "status"},
    ]
    for config in bad_configs:
        kind = "kanban" if config == {"group_by": "title"} else "table"
        if config == {"group_by": "status"}:
            kind = "kanban"
        response = _create_view(
            client,
            headers=manager_headers,
            name="Проверка",
            kind=kind,
            config=config,
        )
        if config == {"group_by": "status"}:
            assert response.status_code == 201, response.text
        elif config == {"group_by": "title"}:
            assert response.status_code == 422
            assert response.json()["error"]["details"]["code"] == "not_groupable"
        else:
            assert response.status_code == 422, (config, response.text)

    forbidden_columns = _create_view(
        client,
        headers=manager_headers,
        name="Скрытое",
        config={"columns": ["title", "amount"]},
    )
    assert forbidden_columns.status_code == 422
    assert forbidden_columns.json()["error"]["details"]["code"] == "field_forbidden"
    forbidden_filter = _create_view(
        client,
        headers=manager_headers,
        name="Фильтр",
        config={"filters": ["amount:gte:10"]},
    )
    assert forbidden_filter.status_code == 422
    assert forbidden_filter.json()["error"]["details"]["code"] == "field_forbidden"
    forbidden_sort = _create_view(
        client,
        headers=manager_headers,
        name="Сортировка",
        config={"sort": "-amount"},
    )
    assert forbidden_sort.status_code == 422
    assert forbidden_sort.json()["error"]["details"]["code"] == "field_forbidden"

    kanban_without_group = _create_view(client, name="Kanban", kind="kanban")
    assert kanban_without_group.status_code == 422
    calendar_without_date = _create_view(client, name="Календарь", kind="calendar")
    assert calendar_without_date.status_code == 422
    calendar_bad_date = _create_view(
        client,
        name="Календарь",
        kind="calendar",
        config={"date_field": "status"},
    )
    assert calendar_bad_date.status_code == 422
    assert calendar_bad_date.json()["error"]["details"]["code"] == "not_date"
    bad_kind = _create_view(client, name="Неизвестный", kind="gallery")
    assert bad_kind.status_code == 422


def test_views_calendar_and_date_field(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(
        modules,
        "date",
        manifest_extra={"value_schema": {"type": ["string", "null"], "format": "date"}},
    )
    settings = make_settings(tmp_path, modules_dir=modules, name="views-date.db")
    app = build_app(settings)
    with TestClient(app) as client:
        make_collection(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {"key": "title", "label": "Название", "type": "text"},
                {"key": "day", "label": "День", "type": "date"},
            ],
        )
        created = _create_view(
            client,
            name="Календарь",
            kind="calendar",
            config={"date_field": "day"},
        )
        assert created.status_code == 201, created.text
        assert created.json()["config"] == {"date_field": "day"}


def test_views_are_isolated_by_tenant(client, admin_headers):
    _deals(client)
    first = _create_view(client, headers=admin_headers, name="Первый")
    assert first.status_code == 201
    first_id = first.json()["id"]
    tenant = client.post(
        "/api/tenants",
        json={"slug": "second", "name": "Второй"},
        headers=admin_headers,
    )
    assert tenant.status_code == 201, tenant.text
    second_headers = {**admin_headers, "X-Tenant": "second"}
    make_collection(client, slug="deals", name="Сделки", fields=FIELDS, headers=second_headers)
    second = _create_view(client, headers=second_headers, name="Второй")
    assert second.status_code == 201
    second_id = second.json()["id"]
    default_items = client.get("/api/collections/deals/views", headers=admin_headers).json()
    assert {item["id"] for item in default_items["items"]} == {first_id}
    second_items = client.get(
        "/api/collections/deals/views",
        headers=second_headers,
    ).json()
    assert {item["id"] for item in second_items["items"]} == {second_id}
    assert client.get(
        f"/api/collections/deals/views/{second_id}",
        headers=admin_headers,
    ).status_code == 404
    assert client.get(
        f"/api/collections/deals/views/{first_id}",
        headers=second_headers,
    ).status_code == 404


def test_field_and_collection_removal_cleans_views(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(
        modules,
        "date",
        manifest_extra={"value_schema": {"type": ["string", "null"], "format": "date"}},
    )
    settings = make_settings(tmp_path, modules_dir=modules, name="views-clean.db")
    app = build_app(settings)
    with TestClient(app) as client:
        make_collection(
            client,
            slug="deals",
            name="Сделки",
            fields=[
                {"key": "title", "label": "Название", "type": "text"},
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
                {"key": "day", "label": "День", "type": "date"},
            ],
        )
        assert insert_record(
            client,
            "deals",
            {"title": "Сделка", "status": "new", "amount": 10, "day": "2026-01-10"},
        ).status_code == 201
        table = _create_view(
            client,
            name="Таблица",
            config={
                "filters": ["status:eq:new"],
                "sort": "-amount",
                "columns": ["title", "status", "day"],
            },
        ).json()
        kanban = _create_view(
            client,
            name="Канбан",
            kind="kanban",
            config={"group_by": "status", "columns": ["title"]},
        ).json()
        calendar = _create_view(
            client,
            name="Календарь",
            kind="calendar",
            config={"date_field": "day"},
        ).json()
        cards = _create_view(
            client,
            name="Карточки",
            kind="cards",
            config={"card_fields": ["title", "status", "day"]},
        ).json()

        draft = create_draft(
            client,
            [{"op": "remove_field", "slug": "deals", "key": "status"}],
        )
        applied = apply_draft(client, draft["id"], confirm=True)
        assert applied.status_code == 200, applied.text
        listed = client.get("/api/collections/deals/views", headers=agent_headers()).json()
        views = {item["id"]: item for item in listed["items"]}
        assert kanban["id"] not in views
        assert views[table["id"]]["config"] == {
            "filters": [],
            "sort": "-amount",
            "columns": ["title", "day"],
        }
        assert views[calendar["id"]]["config"] == {"date_field": "day"}
        assert views[cards["id"]]["config"] == {"card_fields": ["title", "day"]}

        draft = create_draft(
            client,
            [{"op": "remove_field", "slug": "deals", "key": "day"}],
        )
        assert apply_draft(client, draft["id"], confirm=True).status_code == 200
        listed = client.get("/api/collections/deals/views", headers=agent_headers()).json()
        views = {item["id"]: item for item in listed["items"]}
        assert calendar["id"] not in views
        assert views[table["id"]]["config"]["columns"] == ["title"]
        assert views[cards["id"]]["config"]["card_fields"] == ["title"]

        draft = create_draft(client, [{"op": "delete_collection", "slug": "deals"}])
        assert apply_draft(client, draft["id"], confirm=True).status_code == 200
        make_collection(client, slug="deals", name="Сделки", fields=FIELDS)
        listed = client.get("/api/collections/deals/views", headers=agent_headers()).json()
        assert listed["total"] == 0


def test_field_rename_updates_view_config(client):
    _deals(client)
    table = _create_view(
        client,
        name="Таблица",
        config={
            "filters": ["status:eq:new"],
            "sort": "status",
            "columns": ["title", "status"],
        },
    )
    assert table.status_code == 201
    kanban = _create_view(
        client,
        name="Канбан",
        kind="kanban",
        config={"group_by": "status"},
    )
    assert kanban.status_code == 201
    draft = create_draft(
        client,
        [{"op": "rename_field", "slug": "deals", "key": "status", "new_key": "state"}],
    )
    assert apply_draft(client, draft["id"]).status_code == 200
    listed = client.get("/api/collections/deals/views", headers=agent_headers()).json()
    views = {item["id"]: item for item in listed["items"]}
    assert views[table.json()["id"]]["config"] == {
        "filters": ["state:eq:new"],
        "sort": "state",
        "columns": ["title", "state"],
    }
    assert views[kanban.json()["id"]]["config"] == {"group_by": "state"}
