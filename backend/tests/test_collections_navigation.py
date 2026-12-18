from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    collection_schema,
    create_draft,
    make_collection,
    navigation,
    preview_draft,
    run_async,
)

DEAL_FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def test_create_collection_via_draft_appears_in_navigation(client):
    draft = create_draft(
        client,
        [
            {
                "op": "create_collection",
                "slug": "deals",
                "name": "Сделки",
                "icon": "handshake",
                "view": {"kind": "table"},
                "fields": DEAL_FIELDS,
            },
            {"op": "upsert_menu_item", "label": "Сделки", "collection": "deals", "order": 1},
        ],
    )
    assert draft["status"] == "pending"

    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "additive"
    assert {change["kind"] for change in preview["diff"]} == {"collection.create", "menu.upsert"}
    assert [field["key"] for field in preview["proposed"]["deals"]["fields"]] == ["title", "amount"]

    applied = apply_draft(client, draft["id"])
    assert applied.status_code == 200, applied.text
    assert applied.json()["draft"]["status"] == "applied"
    assert applied.json()["result"]["schema_version"] == 1

    payload = navigation(client)
    assert [section["slug"] for section in payload["sections"]] == ["deals"]
    assert [node["label"] for node in payload["menu"]] == ["Сделки"]
    section = payload["sections"][0]
    assert section["schema_version"] == 1
    assert [field["key"] for field in section["fields"]] == ["title", "amount"]
    assert section["breadcrumbs"][0]["label"] == "Главная"
    assert section["breadcrumbs"][-1]["collection_slug"] == "deals"
    assert section["breadcrumbs"][-1]["href"] == "/c/deals"

    schema = collection_schema(client, "deals")
    assert schema["schema_version"] == 1
    assert all(field["module"]["status"] == "active" for field in schema["fields"])

    versions = client.get("/api/collections/deals/versions", headers=agent_headers()).json()
    assert [item["version"] for item in versions["items"]] == [1]
    assert versions["items"][0]["snapshot"]["fields"][0]["key"] == "title"


def test_menu_item_with_missing_collection_is_rejected_and_other_sections_survive(client):
    make_collection(client, slug="deals", name="Сделки")
    draft = create_draft(
        client,
        [{"op": "upsert_menu_item", "label": "Призрак", "collection": "ghost"}],
    )
    assert draft["status"] == "pending"

    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["errors"][0]["code"] == "INVALID_REFERENCE"

    response = apply_draft(client, draft["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_REFERENCE"

    stored = client.get(f"/api/drafts/{draft['id']}", headers=agent_headers()).json()
    assert stored["status"] == "pending"
    assert navigation(client)["sections"][0]["slug"] == "deals"
    assert [node["label"] for node in navigation(client)["menu"]] == ["Сделки"]


def test_navigation_reports_dangling_menu_reference_but_keeps_working(client):
    make_collection(client, slug="deals", name="Сделки")
    ctx = client.app.state.ctx

    async def _seed() -> None:
        async with ctx.engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            await connection.exec_driver_sql(
                'INSERT INTO menu_items (tenant_id, label, "order", collection_id) '
                "VALUES (?, ?, ?, ?)",
                (1, "Битый пункт", 0, 9999),
            )

    run_async(_seed())

    payload = navigation(client)
    assert [section["slug"] for section in payload["sections"]] == ["deals"]
    assert any(warning["code"] == "INVALID_REFERENCE" for warning in payload["warnings"])


def test_delete_collection_draft_cascades_menu(client):
    make_collection(client, slug="deals", name="Сделки")
    draft = create_draft(client, [{"op": "delete_collection", "slug": "deals"}])
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["classification"] == "destructive"
    assert any(
        warning["code"] == "COLLECTION_DELETE" for warning in preview["warnings"]
    )

    response = apply_draft(client, draft["id"], confirm=True)
    assert response.status_code == 200, response.text
    assert navigation(client)["sections"] == []
    assert client.get("/api/collections/deals", headers=agent_headers()).status_code == 404


def test_nested_menu_groups_and_breadcrumbs(client):
    make_collection(client, slug="deals", name="Сделки", menu=False)
    make_collection(client, slug="clients", name="Клиенты", menu=False)
    draft = create_draft(
        client,
        [
            {"op": "upsert_menu_item", "label": "Продажи", "icon": "briefcase", "order": 1},
            {
                "op": "upsert_menu_item",
                "label": "Сделки",
                "collection": "deals",
                "parent": "Продажи",
                "order": 1,
            },
            {
                "op": "upsert_menu_item",
                "label": "Клиенты",
                "collection": "clients",
                "parent": "Продажи",
                "order": 2,
            },
        ],
    )
    assert apply_draft(client, draft["id"]).status_code == 200

    payload = navigation(client)
    assert [node["label"] for node in payload["menu"]] == ["Продажи"]
    group = payload["menu"][0]
    assert group["collection_slug"] is None
    assert group["can_read"] is True
    assert group["can_write"] is False
    assert [child["collection_slug"] for child in group["children"]] == ["deals", "clients"]
    assert [child["can_write"] for child in group["children"]] == [True, True]

    clients_section = next(
        section for section in payload["sections"] if section["slug"] == "clients"
    )
    assert [crumb["label"] for crumb in clients_section["breadcrumbs"]] == [
        "Главная",
        "Продажи",
        "Клиенты",
    ]
    assert clients_section["breadcrumbs"][-1]["href"] == "/c/clients"
    assert [crumb["href"] for crumb in clients_section["breadcrumbs"]] == [
        "/",
        "/",
        "/c/clients",
    ]
