from __future__ import annotations

from helpers import (
    apply_draft,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    preview_draft,
)


def test_default_and_computed_values_are_applied_on_create_and_update(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "first", "label": "Имя", "type": "text"},
            {"key": "last", "label": "Фамилия", "type": "text"},
            {
                "key": "full",
                "label": "Полное имя",
                "type": "text",
                "config": {"computed": "{first} {last}"},
            },
            {"key": "price", "label": "Цена", "type": "number", "config": {"default": 100}},
            {"key": "quantity", "label": "Количество", "type": "number", "config": {"default": 2}},
            {
                "key": "total",
                "label": "Итого",
                "type": "number",
                "config": {"computed": "price * quantity"},
            },
        ],
    )
    created = insert_record(client, "deals", {"first": "Анна", "last": "Иванова"})
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["full"] == "Анна Иванова"
    assert data["price"] == 100
    assert data["quantity"] == 2
    assert data["total"] == 200

    record_id = created.json()["id"]
    patched = client.patch(
        f"/api/collections/deals/records/{record_id}",
        json={"price": 50, "first": "Мария"},
        headers={"X-CRM-Agent-Key": "test-agent-key-0123456789"},
    )
    assert patched.status_code == 200, patched.text
    data = patched.json()["data"]
    assert data["full"] == "Мария Иванова"
    assert data["price"] == 50
    assert data["quantity"] == 2
    assert data["total"] == 100


def test_concatenation_operator_works_in_computed_field(client):
    make_collection(
        client,
        slug="contacts",
        name="Контакты",
        fields=[
            {"key": "first", "label": "Имя", "type": "text"},
            {"key": "last", "label": "Фамилия", "type": "text"},
            {
                "key": "label",
                "label": "Метка",
                "type": "text",
                "config": {"computed": "first + ' ' + last"},
            },
            {
                "key": "code",
                "label": "Код",
                "type": "text",
                "config": {"computed": "'C-' & first"},
            },
        ],
    )
    created = insert_record(client, "contacts", {"first": "Олег", "last": "Петров"})
    assert created.status_code == 201, created.text
    assert created.json()["data"]["label"] == "Олег Петров"
    assert created.json()["data"]["code"] == "C-Олег"


def test_unique_violation_rejects_duplicate_and_audits_nothing_saved(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "email", "label": "Email", "type": "text", "config": {"unique": True}},
        ],
    )
    first = insert_record(client, "deals", {"email": "same@example.com"})
    assert first.status_code == 201, first.text

    duplicate = insert_record(client, "deals", {"email": "same@example.com"})
    assert duplicate.status_code == 422
    error = duplicate.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "email" in error["details"]["fields"]
    assert error["details"]["code"] == "unique_violation"
    assert list_records(client, "deals")["total"] == 1

    record_id = first.json()["id"]
    second = insert_record(client, "deals", {"email": "other@example.com"})
    assert second.status_code == 201
    conflict = client.patch(
        f"/api/collections/deals/records/{second.json()['id']}",
        json={"email": "same@example.com"},
        headers={"X-CRM-Agent-Key": "test-agent-key-0123456789"},
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["details"]["fields"]["email"] == "значение уже используется"
    fetched = client.get(
        f"/api/collections/deals/records/{second.json()['id']}",
        headers={"X-CRM-Agent-Key": "test-agent-key-0123456789"},
    ).json()
    assert fetched["data"]["email"] == "other@example.com"
    self_patch = client.patch(
        f"/api/collections/deals/records/{record_id}",
        json={"email": "same@example.com"},
        headers={"X-CRM-Agent-Key": "test-agent-key-0123456789"},
    )
    assert self_patch.status_code == 200


def test_required_rejects_whitespace_and_empty_collections(client):
    make_collection(
        client,
        slug="notes",
        name="Заметки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "requisites", "label": "Реквизиты", "type": "requisites", "required": True},
        ],
    )
    whitespace = insert_record(client, "notes", {"title": "   ", "requisites": {"inn": "123"}})
    assert whitespace.status_code == 422
    assert whitespace.json()["error"]["details"]["fields"]["title"] == "обязательное поле"

    empty_object = insert_record(client, "notes", {"title": "Заметка", "requisites": {}})
    assert empty_object.status_code == 422
    assert empty_object.json()["error"]["details"]["fields"]["requisites"] == "обязательное поле"

    ok = insert_record(client, "notes", {"title": "Заметка", "requisites": {"bank": "Банк"}})
    assert ok.status_code == 201, ok.text


def test_max_length_is_enforced_by_core_before_module(client):
    make_collection(
        client,
        slug="notes",
        name="Заметки",
        fields=[{"key": "code", "label": "Код", "type": "text", "config": {"max_length": 3}}],
    )
    too_long = insert_record(client, "notes", {"code": "abcd"})
    assert too_long.status_code == 422
    error = too_long.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "code" in error["details"]["fields"]
    assert "длиннее 3" in error["details"]["fields"]["code"]
    ok = insert_record(client, "notes", {"code": "abc"})
    assert ok.status_code == 201


def test_preview_warns_when_adding_unique_or_required_to_existing_records(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {"key": "email", "label": "Email", "type": "text"},
        ],
    )
    assert insert_record(
        client,
        "deals",
        {"title": "Первая", "email": "same@example.com"},
    ).status_code == 201
    assert insert_record(
        client,
        "deals",
        {"title": "Вторая", "email": "same@example.com"},
    ).status_code == 201

    unique_draft = create_draft(
        client,
        [
            {
                "op": "update_field",
                "slug": "deals",
                "key": "email",
                "config": {"unique": True},
            },
        ],
    )
    preview = preview_draft(client, unique_draft["id"])["preview"]
    warning = next(
        warning
        for warning in preview["warnings"]
        if warning["code"] == "FIELD_CONSTRAINT_VIOLATION" and warning["constraint"] == "unique"
    )
    assert warning["field"] == "email"
    assert warning["records"] == 2
    assert warning["duplicates"] == 1
    assert "same" not in warning["message"]

    required_draft = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "phone",
                "label": "Телефон",
                "type": "phone",
                "required": True,
            },
        ],
    )
    preview = preview_draft(client, required_draft["id"])["preview"]
    warning = next(
        warning
        for warning in preview["warnings"]
        if warning["code"] == "FIELD_CONSTRAINT_VIOLATION"
        and warning["constraint"] == "required"
    )
    assert warning["field"] == "phone"
    assert warning["records"] == 2
    assert [field["key"] for field in collection_schema(client, "deals")["fields"]] == [
        "title",
        "email",
    ]


def test_invalid_computed_expression_and_reference_are_rejected(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "price", "label": "Цена", "type": "number"}],
    )
    invalid = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "bad",
                "label": "Плохое",
                "type": "number",
                "config": {"computed": "price +"},
            },
        ],
    )
    preview = preview_draft(client, invalid["id"])["preview"]
    assert preview["errors"]
    assert preview["errors"][0]["code"] == "VALIDATION_ERROR"
    assert apply_draft(client, invalid["id"]).status_code == 422

    unknown = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "bad",
                "label": "Плохое",
                "type": "number",
                "config": {"computed": "missing * 2"},
            },
        ],
    )
    preview = preview_draft(client, unknown["id"])["preview"]
    assert preview["errors"]
    assert "missing" in preview["errors"][0]["message"]
    assert apply_draft(client, unknown["id"]).status_code == 422

    self_ref = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "loop",
                "label": "Петля",
                "type": "number",
                "config": {"computed": "loop + 1"},
            },
        ],
    )
    preview = preview_draft(client, self_ref["id"])["preview"]
    assert preview["errors"]
    assert "себя" in preview["errors"][0]["message"]
