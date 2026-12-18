from __future__ import annotations

from helpers import (
    agent_headers,
    apply_draft,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    preview_draft,
)


def _relation_schema(client) -> None:
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "phone", "label": "Телефон", "type": "text"},
        ],
    )
    make_collection(
        client,
        slug="tags",
        name="Теги",
        fields=[{"key": "name", "label": "Имя", "type": "text", "required": True}],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "amount", "label": "Сумма", "type": "number"},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": "restrict"},
            },
            {
                "key": "tags",
                "label": "Теги",
                "type": "ref_many",
                "config": {"target": "tags", "on_delete": "cascade"},
            },
            {
                "key": "company_phone",
                "label": "Телефон компании",
                "type": "lookup",
                "config": {"ref": "company", "field": "phone"},
            },
        ],
    )


def test_relation_field_modules_are_active_and_configured(client) -> None:
    response = client.get("/api/modules", headers=agent_headers())
    assert response.status_code == 200
    names = set(response.json()["active"])
    assert {"ref", "ref_many", "lookup", "rollup"} <= names

    _relation_schema(client)
    schema = client.get("/api/collections/deals", headers=agent_headers()).json()
    fields = {field["key"]: field for field in schema["fields"]}
    assert fields["company"]["module"]["status"] == "active"
    assert fields["company"]["config"]["target"] == "companies"
    assert fields["company_phone"]["config"] == {"ref": "company", "field": "phone"}

    catalog = client.get("/api/catalog", headers=agent_headers()).json()
    modules = {module["name"] for module in catalog["modules"]}
    assert {"ref", "ref_many", "lookup", "rollup"} <= modules
    markdown = client.get("/api/catalog.md", headers=agent_headers()).text
    assert "target=companies" in markdown


def test_relation_field_preview_validates_target_and_config(client) -> None:
    _relation_schema(client)
    bad_target = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "owner",
                "label": "Владелец",
                "type": "ref",
                "config": {"target": "missing"},
            },
        ],
    )
    preview = preview_draft(client, bad_target["id"])["preview"]
    assert preview["classification"] == "invalid"
    assert any(error["code"] == "INVALID_REFERENCE" for error in preview["errors"])
    applied = apply_draft(client, bad_target["id"])
    assert applied.status_code == 409
    assert applied.json()["error"]["code"] == "INVALID_REFERENCE"

    bad_lookup = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "bad_lookup",
                "label": "Плохое",
                "type": "lookup",
                "config": {"ref": "missing", "field": "phone"},
            },
        ],
    )
    preview = preview_draft(client, bad_lookup["id"])["preview"]
    assert preview["classification"] == "invalid"
    assert any(error["code"] == "VALIDATION_ERROR" for error in preview["errors"])

    bad_rollup = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "deals",
                "key": "bad_rollup",
                "label": "Плохое",
                "type": "rollup",
                "config": {"function": "unknown", "field": "amount", "ref": "company"},
            },
        ],
    )
    preview = preview_draft(client, bad_rollup["id"])["preview"]
    assert preview["classification"] == "invalid"


def test_ref_and_ref_many_validate_existing_and_not_deleted_targets(client) -> None:
    _relation_schema(client)
    company = insert_record(client, "companies", {"title": "ООО Ромашка"}).json()
    tag = insert_record(client, "tags", {"name": "важный"}).json()
    created = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"], "tags": [tag["id"]]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["data"]["company"] == company["id"]
    assert created.json()["data"]["tags"] == [tag["id"]]

    missing = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": 9999},
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "company" in missing.json()["error"]["details"]["fields"]

    missing_many = insert_record(
        client,
        "deals",
        {"title": "Сделка", "tags": [tag["id"], 8888]},
    )
    assert missing_many.status_code == 422
    assert "tags" in missing_many.json()["error"]["details"]["fields"]

    deleted = client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    )
    assert deleted.status_code == 409
    assert deleted.json()["error"]["code"] == "RECORD_IN_USE"

    assert client.delete(
        f"/api/collections/tags/records/{tag['id']}",
        headers=agent_headers(),
    ).status_code == 204
    deleted_target = insert_record(
        client,
        "deals",
        {"title": "Сделка", "tags": [tag["id"]]},
    )
    assert deleted_target.status_code == 422
    assert "удалена" in deleted_target.json()["error"]["details"]["fields"]["tags"]


def test_lookup_and_rollup_are_computed_on_read(client) -> None:
    _relation_schema(client)
    company = insert_record(
        client,
        "companies",
        {"title": "ООО Ромашка", "phone": "+70000000000"},
    ).json()
    add_rollups = create_draft(
        client,
        [
            {
                "op": "add_field",
                "slug": "companies",
                "key": "total_amount",
                "label": "Сумма сделок",
                "type": "rollup",
                "config": {
                    "function": "sum",
                    "field": "amount",
                    "ref": "company",
                    "target": "deals",
                },
            },
            {
                "op": "add_field",
                "slug": "companies",
                "key": "avg_amount",
                "label": "Средняя сумма",
                "type": "rollup",
                "config": {
                    "function": "avg",
                    "field": "amount",
                    "ref": "company",
                    "target": "deals",
                },
            },
            {
                "op": "add_field",
                "slug": "companies",
                "key": "deal_count",
                "label": "Число сделок",
                "type": "rollup",
                "config": {
                    "function": "count",
                    "ref": "company",
                    "target": "deals",
                },
            },
        ],
    )
    preview = preview_draft(client, add_rollups["id"])["preview"]
    assert preview["errors"] == []
    assert apply_draft(client, add_rollups["id"]).status_code == 200

    deal = insert_record(
        client,
        "deals",
        {"title": "Сделка 1", "company": company["id"], "amount": 100},
    )
    assert deal.status_code == 201, deal.text
    assert deal.json()["data"]["company_phone"] == "+70000000000"
    insert_record(
        client,
        "deals",
        {"title": "Сделка 2", "company": company["id"], "amount": 250.5},
    )
    insert_record(
        client,
        "deals",
        {"title": "Сделка 3", "company": company["id"], "amount": 50},
    )

    fetched = client.get(
        f"/api/collections/deals/records/{deal.json()['id']}",
        headers=agent_headers(),
    ).json()
    assert fetched["data"]["company_phone"] == "+70000000000"

    patched_company = client.patch(
        f"/api/collections/companies/records/{company['id']}",
        json={"phone": "+71111111111"},
        headers=agent_headers(),
    )
    assert patched_company.status_code == 200
    updated = client.get(
        f"/api/collections/deals/records/{deal.json()['id']}",
        headers=agent_headers(),
    ).json()
    assert updated["data"]["company_phone"] == "+71111111111"

    empty_company = insert_record(
        client,
        "companies",
        {"title": "Пустая компания"},
    ).json()
    listing = list_records(client, "companies")
    company_data = listing["items"][0]["data"]
    assert company_data["total_amount"] == 400.5
    assert company_data["avg_amount"] == 133.5
    assert company_data["deal_count"] == 3

    filtered = list_records(
        client,
        "companies",
        params={"filter": "total_amount:gte:400"},
    )
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == company["id"]
    sorted_companies = list_records(
        client,
        "companies",
        params={"sort": "-deal_count"},
    )
    assert [item["id"] for item in sorted_companies["items"]] == [
        company["id"],
        empty_company["id"],
    ]
    filtered_lookup = list_records(
        client,
        "deals",
        params={"filter": "company_phone:contains:7111"},
    )
    assert filtered_lookup["total"] == 3


def test_ref_many_local_lookup_and_rollup(client) -> None:
    _relation_schema(client)
    make_collection(
        client,
        slug="contacts",
        name="Контакты",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {
                "key": "deals",
                "label": "Сделки",
                "type": "ref_many",
                "config": {"target": "deals"},
            },
            {
                "key": "deal_titles",
                "label": "Названия сделок",
                "type": "lookup",
                "config": {"ref": "deals", "field": "title"},
            },
            {
                "key": "deal_sum",
                "label": "Сумма сделок",
                "type": "rollup",
                "config": {"function": "sum", "field": "amount", "ref": "deals"},
            },
        ],
    )
    first = insert_record(client, "deals", {"title": "Первая", "amount": 10}).json()
    second = insert_record(client, "deals", {"title": "Вторая", "amount": 20}).json()
    contact = insert_record(
        client,
        "contacts",
        {"title": "Контакт", "deals": [first["id"], second["id"]]},
    )
    assert contact.status_code == 201, contact.text
    data = contact.json()["data"]
    assert data["deal_titles"] == ["Первая", "Вторая"]
    assert data["deal_sum"] == 30
    schema = client.get("/api/collections/contacts", headers=agent_headers()).json()
    assert {
        field["key"] for field in schema["fields"]
    } >= {"deals", "deal_titles", "deal_sum"}


def test_include_expands_refs_and_supports_nested_paths(client) -> None:
    make_collection(
        client,
        slug="contacts",
        name="Контакты",
        fields=[{"key": "title", "label": "Название", "type": "text"}],
    )
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "owner",
                "label": "Владелец",
                "type": "ref",
                "config": {"target": "contacts", "on_delete": "set_null"},
            },
        ],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": "cascade"},
            },
        ],
    )
    owner = insert_record(client, "contacts", {"title": "Владелец"}).json()
    company = insert_record(
        client,
        "companies",
        {"title": "Компания", "owner": owner["id"]},
    ).json()
    deal = insert_record(client, "deals", {"title": "Сделка", "company": company["id"]}).json()

    fetched = client.get(
        f"/api/collections/deals/records/{deal['id']}",
        params={"include": "company.owner"},
        headers=agent_headers(),
    )
    assert fetched.status_code == 200, fetched.text
    expanded = fetched.json()["expanded"]
    assert expanded["company"]["data"]["title"] == "Компания"
    assert expanded["company"]["expanded"]["owner"]["data"]["title"] == "Владелец"

    listed = list_records(
        client,
        "deals",
        params={"expand": "company"},
    )
    assert listed["items"][0]["expanded"]["company"]["id"] == company["id"]

    too_deep = client.get(
        f"/api/collections/deals/records/{deal['id']}",
        params={"include": "company.owner.a.b"},
        headers=agent_headers(),
    )
    assert too_deep.status_code == 422
    assert too_deep.json()["error"]["details"]["max_depth"] == 3


def test_read_only_lookup_rejects_input_values(client) -> None:
    _relation_schema(client)
    company = insert_record(client, "companies", {"title": "Компания", "phone": "1"}).json()
    response = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"], "company_phone": "подделка"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"]["company_phone"] == "поле только для чтения"

    created = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"]},
    ).json()
    patched = client.patch(
        f"/api/collections/deals/records/{created['id']}",
        json={"company_phone": "подделка"},
        headers=agent_headers(),
    )
    assert patched.status_code == 422
    assert patched.json()["error"]["details"]["fields"]["company_phone"] == "поле только для чтения"
