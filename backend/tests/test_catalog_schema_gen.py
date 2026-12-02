"""Auto-catalog, CLI export and heuristic schema generation."""

from __future__ import annotations

import json

from helpers import (
    FIELD_MODULES_DIR,
    agent_headers,
    apply_draft,
    make_collection,
    navigation,
)

from crm_core.cli import main as cli_main
from crm_core.config import get_settings


def test_catalog_json_and_markdown_generated_from_metadata(client):
    make_collection(client, slug="deals", name="Сделки")
    catalog = client.get("/api/catalog", headers=agent_headers()).json()
    assert catalog["core_version"] == "0.1.0"
    assert catalog["api_version"] == "1"
    assert [collection["slug"] for collection in catalog["collections"]] == ["deals"]
    assert catalog["collections"][0]["fields"][0]["key"] == "title"
    modules = {module["name"]: module for module in catalog["modules"]}
    assert modules["text"]["status"] == "active"
    assert modules["text"]["input_component"] == "TextField"
    assert catalog["counts"] == {"collections": 1, "modules": len(modules)}

    markdown = client.get("/api/catalog.md", headers=agent_headers())
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "## Модули полей" in markdown.text
    assert "### Сделки (`deals`)" in markdown.text
    assert "| title | Название | text |" in markdown.text


def test_cli_init_and_catalog_export(tmp_path, monkeypatch):
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    get_settings.cache_clear()
    try:
        assert cli_main(["init"]) == 0

        json_out = tmp_path / "catalog.json"
        assert cli_main(["catalog", "--out", str(json_out)]) == 0
        payload = json.loads(json_out.read_text(encoding="utf-8"))
        assert payload["core_version"] == "0.1.0"
        assert payload["collections"] == []

        markdown_out = tmp_path / "catalog.md"
        assert cli_main(["catalog", "--out", str(markdown_out)]) == 0
        assert markdown_out.read_text(encoding="utf-8").startswith("# Каталог ЦРМ")
    finally:
        get_settings.cache_clear()


def test_schema_generation_from_text_prompt(client):
    prompt = "Создай коллекцию Сделки с полями: телефон, статус: новый, в работе, успешно, сумма"
    response = client.post(
        "/api/schema/generate",
        json={"prompt": prompt},
        headers=agent_headers(),
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    draft = payload["draft"]
    assert draft["status"] == "pending"
    assert payload["preview"]["classification"] == "additive"

    operation = draft["operations"][0]
    assert operation["op"] == "create_collection"
    assert operation["slug"] == "sdelki"
    assert operation["name"] == "Сделки"
    fields = {field["key"]: field for field in operation["fields"]}
    assert fields["phone"]["type"] == "phone"
    assert fields["status"]["type"] == "status"
    assert [option["label"] for option in fields["status"]["config"]["options"]] == [
        "новый",
        "в работе",
        "успешно",
    ]
    assert fields["amount"]["type"] == "number"
    assert draft["operations"][1]["op"] == "upsert_menu_item"

    assert apply_draft(client, draft["id"]).status_code == 200
    assert [section["slug"] for section in navigation(client)["sections"]] == ["sdelki"]

    repeated = client.post(
        "/api/schema/generate",
        json={"prompt": "Создай коллекцию Сделки с полями: телефон"},
        headers=agent_headers(),
    ).json()["draft"]
    assert repeated["operations"][0]["slug"] == "sdelki-2"

    blank = client.post("/api/schema/generate", json={"prompt": "   "}, headers=agent_headers())
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "VALIDATION_ERROR"


def test_schema_generation_uses_prefix_name_without_collection_keyword(client):
    """DoD-промпт «Сделки: ...» без слова «коллекция» даёт раздел «Сделки», а не «Новая коллекция»."""
    prompt = "Сделки: название, сумма, статус, телефон клиента"
    response = client.post("/api/schema/generate", json={"prompt": prompt}, headers=agent_headers())
    assert response.status_code == 201, response.text
    operation = response.json()["draft"]["operations"][0]
    assert operation["name"] == "Сделки"
    assert operation["slug"] == "sdelki"
    fields = {field["key"]: field for field in operation["fields"]}
    assert {"title", "amount", "status", "phone"} <= set(fields)
    assert fields["status"]["type"] == "status"

    fallback = client.post(
        "/api/schema/generate",
        json={"prompt": "создай: телефон"},
        headers=agent_headers(),
    ).json()["draft"]["operations"][0]
    assert fallback["name"] == "Новая коллекция"
