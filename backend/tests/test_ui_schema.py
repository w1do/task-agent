from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    build_app,
    copy_field_modules,
    login,
    make_collection,
    make_settings,
    write_module,
)

WIDGETS = {
    "text",
    "textarea",
    "number",
    "money",
    "date",
    "datetime",
    "select",
    "multiselect",
    "checkbox",
    "phone",
    "email",
    "url",
    "status",
    "ref",
    "ref_many",
    "readonly",
    "color",
    "json",
}


def test_all_builtin_modules_declare_valid_ui_schema(client):
    payload = client.get("/api/modules", headers=agent_headers()).json()
    assert payload["rejected"] == []
    assert payload["active"]
    for module in payload["modules"]:
        schema = module.get("ui_schema")
        assert isinstance(schema, dict), module["name"]
        assert schema["widget"] in WIDGETS, module["name"]
        assert isinstance(schema.get("props"), dict), module["name"]
        assert schema.get("list_cell"), module["name"]
        assert schema.get("filter"), module["name"]


def test_collection_fields_expose_manifest_and_hook_ui_schema(client):
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[{"key": "name", "label": "Название", "type": "text"}],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "note",
                "label": "Заметка",
                "type": "text",
                "config": {"multiline": True},
            },
            {
                "key": "status",
                "label": "Статус",
                "type": "status",
                "config": {
                    "options": [
                        {"value": "new", "label": "Новый", "color": "blue"},
                        {"value": "won", "label": "Успешно", "color": "green"},
                    ],
                },
            },
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies"},
            },
        ],
    )
    schema = client.get("/api/collections/deals", headers=agent_headers()).json()
    fields = {field["key"]: field for field in schema["fields"]}
    assert fields["title"]["ui_schema"]["widget"] == "text"
    assert fields["note"]["ui_schema"]["widget"] == "textarea"
    status_schema = fields["status"]["ui_schema"]
    assert status_schema["widget"] == "select"
    assert status_schema["props"]["options"] == [
        {"value": "new", "label": "Новый", "color": "blue"},
        {"value": "won", "label": "Успешно", "color": "green"},
    ]
    assert status_schema["list_cell"] == "status"
    assert fields["company"]["ui_schema"]["widget"] == "ref"
    assert fields["company"]["ui_schema"]["props"]["target"] == "companies"

    navigation = client.get("/api/navigation", headers=agent_headers()).json()
    sections = {section["slug"]: section for section in navigation["sections"]}
    nav_fields = {field["key"]: field for field in sections["deals"]["fields"]}
    assert nav_fields["status"]["ui_schema"]["widget"] == "select"

    catalog = client.get("/api/catalog", headers=agent_headers()).json()
    collection = next(item for item in catalog["collections"] if item["slug"] == "deals")
    catalog_fields = {field["key"]: field for field in collection["fields"]}
    assert catalog_fields["status"]["ui_schema"]["props"]["options"][0]["value"] == "new"
    text_module = next(item for item in catalog["modules"] if item["name"] == "text")
    assert text_module["ui_schema"]["widget"] == "text"
    markdown = client.get("/api/catalog.md", headers=agent_headers()).text
    assert "Виджет" in markdown
    assert "select" in markdown


def test_ui_schema_respects_hidden_fields(client, admin_headers):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "note", "label": "Заметка", "type": "text"},
        ],
    )
    user = client.post(
        "/api/users",
        json={"email": "manager@example.com", "password": "manager-pass"},
        headers=admin_headers,
    ).json()
    assert client.put(
        f"/api/users/{user['id']}/permissions",
        json={
            "collection": "deals",
            "can_read": True,
            "field_read_deny": ["note"],
        },
        headers=admin_headers,
    ).status_code == 200
    manager_headers = login(client, "manager@example.com", "manager-pass")
    schema = client.get("/api/collections/deals", headers=manager_headers).json()
    assert [field["key"] for field in schema["fields"]] == ["title"]
    assert schema["fields"][0]["ui_schema"]["widget"] == "text"


def test_unknown_widget_in_manifest_is_rejected(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(
        modules,
        "bad_widget",
        manifest_extra={"ui_schema": {"widget": "unknown"}},
    )
    app = build_app(make_settings(tmp_path, modules_dir=modules, name="bad-ui.db"))
    with TestClient(app) as client:
        payload = client.get("/api/modules", headers=agent_headers()).json()
        module = next(item for item in payload["modules"] if item["name"] == "bad_widget")
        assert module["status"] == "rejected"
        assert "манифест" in module["error"].lower()


def test_unknown_widget_from_hook_is_rejected(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    write_module(
        modules,
        "bad_hook",
        module_source='def ui_schema(config):\n    return {"widget": "unknown"}\n',
        manifest_extra={"ui_schema": {"widget": "text"}},
    )
    app = build_app(make_settings(tmp_path, modules_dir=modules, name="bad-hook.db"))
    with TestClient(app) as client:
        payload = client.get("/api/modules", headers=agent_headers()).json()
        module = next(item for item in payload["modules"] if item["name"] == "bad_hook")
        assert module["status"] == "rejected"
        assert "ui_schema" in module["error"]
