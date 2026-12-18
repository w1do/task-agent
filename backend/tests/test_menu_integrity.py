from __future__ import annotations

import pytest
from helpers import (
    apply_draft,
    create_draft,
    make_collection,
    navigation,
    preview_draft,
    run_async,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from crm_core.models import MenuItem


def test_menu_label_is_unique_within_parent_in_database(client):
    ctx = client.app.state.ctx

    async def _check() -> None:
        async with ctx.session_factory() as session:
            parent = MenuItem(label="Продажи", order=0)
            session.add(parent)
            await session.flush()
            session.add(MenuItem(label="Сделки", order=1, parent_id=parent.id))
            await session.commit()

        async with ctx.session_factory() as session:
            parent_id = await session.scalar(
                select(MenuItem.id).where(MenuItem.label == "Продажи"),
            )
            session.add(MenuItem(label="Сделки", order=2, parent_id=parent_id))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

    run_async(_check())


def test_duplicate_menu_label_rename_conflicts(client):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    menu = navigation(client)["menu"]
    clients_id = next(item["id"] for item in menu if item["label"] == "Клиенты")

    draft = create_draft(
        client,
        [
            {
                "op": "upsert_menu_item",
                "id": clients_id,
                "label": "Сделки",
                "collection": "clients",
            },
        ],
    )
    preview = preview_draft(client, draft["id"])["preview"]
    assert preview["errors"]
    assert preview["errors"][0]["code"] == "NAME_CONFLICT"
    response = apply_draft(client, draft["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NAME_CONFLICT"
    labels = [item["label"] for item in navigation(client)["menu"]]
    assert labels == ["Сделки", "Клиенты"]


def test_menu_parent_cycles_are_rejected(client):
    collection_draft = create_draft(
        client,
        [
            {
                "op": "create_collection",
                "slug": "deals",
                "name": "Сделки",
                "fields": [{"key": "title", "label": "Название", "type": "text"}],
            },
            {"op": "upsert_menu_item", "label": "Группа", "order": 0},
            {"op": "upsert_menu_item", "label": "Сделки", "collection": "deals", "parent": "Группа"},
            {"op": "upsert_menu_item", "label": "Дочерняя", "parent": "Сделки"},
        ],
    )
    assert apply_draft(client, collection_draft["id"]).status_code == 200

    self_cycle = create_draft(
        client,
        [{"op": "upsert_menu_item", "label": "Группа", "parent": "Группа"}],
    )
    preview = preview_draft(client, self_cycle["id"])["preview"]
    assert preview["errors"]
    assert preview["errors"][0]["code"] == "INVALID_REFERENCE"
    assert preview["errors"][0]["details"]["details"]["code"] == "menu_cycle"
    response = apply_draft(client, self_cycle["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_REFERENCE"
    assert "menu_cycle" in response.text

    descendant_cycle = create_draft(
        client,
        [{"op": "upsert_menu_item", "label": "Группа", "parent": "Дочерняя"}],
    )
    preview = preview_draft(client, descendant_cycle["id"])["preview"]
    assert preview["errors"]
    assert preview["errors"][0]["details"]["details"]["code"] == "menu_cycle"
    response = apply_draft(client, descendant_cycle["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_REFERENCE"

    menu = navigation(client)["menu"]
    assert menu[0]["label"] == "Группа"
    assert menu[0]["children"][0]["label"] == "Сделки"
    assert menu[0]["children"][0]["collection_slug"] == "deals"
