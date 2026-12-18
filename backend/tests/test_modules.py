from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    apply_draft,
    build_app,
    copy_field_modules,
    create_draft,
    make_collection,
    make_settings,
    navigation,
    write_module,
)


def test_base_modules_are_registered(client):
    payload = client.get("/api/modules", headers=agent_headers()).json()
    names = {module["name"] for module in payload["modules"]}
    assert {
        "text",
        "number",
        "status",
        "phone",
        "first_name",
        "last_name",
        "requisites",
    } <= names
    assert payload["rejected"] == []
    text = next(module for module in payload["modules"] if module["name"] == "text")
    assert text["status"] == "active"
    assert text["input_component"] == "TextField"
    assert text["core_compat"] == ">=0.1.0 <1.0.0"
    assert text["value_schema"]["type"] == ["string", "null"]


def _app_with_broken_modules(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(modules, "broken", manifest_extra={"title": ""})
    write_module(modules, "future", core_compat=">=2.0.0 <3.0.0")
    write_module(
        modules,
        "exploding",
        module_source="def migrate_from_text(value, config):\n    raise RuntimeError('boom')\n",
        manifest_extra={
            "migrations": [{"handler": "migrate_from_text", "from_module": "text"}],
        },
    )
    return build_app(make_settings(tmp_path, modules_dir=modules, name="modules.db"))


def test_invalid_modules_are_rejected_and_the_rest_keeps_working(tmp_path):
    app = _app_with_broken_modules(tmp_path)
    with TestClient(app) as client:
        payload = client.get("/api/modules", headers=agent_headers()).json()
        by_name = {module["name"]: module for module in payload["modules"]}
        assert by_name["text"]["status"] == "active"
        assert by_name["broken"]["status"] == "rejected"
        assert "манифест" in by_name["broken"]["error"].lower()
        assert by_name["future"]["status"] == "rejected"
        assert "core_compat" in by_name["future"]["error"]
        assert by_name["exploding"]["status"] == "rejected"
        assert "падает" in by_name["exploding"]["error"]

        registrations = client.get(
            "/api/modules/registrations",
            headers=agent_headers(),
        ).json()["items"]
        statuses = {row["name"]: row["status"] for row in registrations}
        assert statuses["broken"] == "rejected"
        assert statuses["text"] == "active"

        make_collection(client, slug="notes", name="Заметки")
        assert [section["slug"] for section in navigation(client)["sections"]] == ["notes"]

        draft = create_draft(
            client,
            [
                {
                    "op": "create_collection",
                    "slug": "ghost",
                    "name": "Призрачная коллекция",
                    "fields": [{"key": "field", "label": "Поле", "type": "future"}],
                },
            ],
        )
        response = apply_draft(client, draft["id"])
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "MODULE_REJECTED"


def test_module_rescan_and_register_new_module(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    app = build_app(make_settings(tmp_path, modules_dir=modules, name="rescan.db"))
    with TestClient(app) as client:
        write_module(
            modules,
            "rating",
            title="Оценка",
            module_source=(
                "def validate(value, config):\n"
                "    if not isinstance(value, int) or not 1 <= value <= 5:\n"
                "        raise ValueError('оценка должна быть целым числом от 1 до 5')\n"
                "    return value\n"
            ),
            manifest_extra={"value_schema": {"type": ["integer", "null"]}},
        )
        unconfirmed = client.post("/api/modules/rescan", headers=agent_headers())
        assert unconfirmed.status_code == 409
        response = client.post("/api/modules/rescan?confirm=true", headers=agent_headers())
        assert response.status_code == 200
        assert any(
            module["name"] == "rating" and module["status"] == "untrusted_changed"
            for module in response.json()["modules"]
        )

        trusted = client.post("/api/modules/rating/trust?confirm=true", headers=agent_headers())
        assert trusted.status_code == 200
        assert trusted.json()["status"] == "active"

        response = client.post("/api/modules/rating/register?confirm=true", headers=agent_headers())
        assert response.status_code == 200
        assert response.json()["name"] == "rating"

        make_collection(
            client,
            slug="reviews",
            name="Отзывы",
            fields=[{"key": "score", "label": "Оценка", "type": "rating"}],
        )
        record = client.post(
            "/api/collections/reviews/records",
            json={"score": 5},
            headers=agent_headers(),
        )
        assert record.status_code == 201
        assert record.json()["data"]["score"] == 5

        invalid = client.post(
            "/api/collections/reviews/records",
            json={"score": 9},
            headers=agent_headers(),
        )
        assert invalid.status_code == 422
        assert "score" in invalid.json()["error"]["details"]["fields"]


def test_module_config_is_validated_against_manifest_schema(client):
    make_collection(client, slug="notes", name="Заметки")
    draft = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "notes",
                "key": "status",
                "label": "Статус",
                "type": "status",
                "config": {},
            },
        ],
    )
    response = apply_draft(client, draft["id"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
