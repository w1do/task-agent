from __future__ import annotations

from helpers import (
    agent_headers,
    audit_entries,
    insert_record,
    list_records,
    make_collection,
)


def _ref_schema(client, on_delete: str = "restrict") -> None:
    make_collection(
        client,
        slug="companies",
        name="Компании",
        fields=[{"key": "title", "label": "Название", "type": "text", "required": True}],
    )
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {
                "key": "company",
                "label": "Компания",
                "type": "ref",
                "config": {"target": "companies", "on_delete": on_delete},
            },
        ],
    )


def test_restrict_blocks_delete_and_reports_references(client) -> None:
    _ref_schema(client, "restrict")
    company = insert_record(client, "companies", {"title": "Компания"}).json()
    first = insert_record(
        client,
        "deals",
        {"title": "Первая", "company": company["id"]},
    ).json()
    second = insert_record(
        client,
        "deals",
        {"title": "Вторая", "company": company["id"]},
    ).json()
    response = client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "RECORD_IN_USE"
    details = error["details"]
    assert details["count"] == 2
    assert set(details["record_ids"]) == {first["id"], second["id"]}
    reference = details["references"][0]
    assert reference["collection"] == "deals"
    assert reference["field"] == "company"
    assert reference["count"] == 2
    assert set(reference["record_ids"]) == {first["id"], second["id"]}
    assert list_records(client, "companies")["total"] == 1
    deal = client.get(
        f"/api/collections/deals/records/{first['id']}",
        headers=agent_headers(),
    ).json()
    assert deal["data"]["company"] == company["id"]


def test_set_null_clears_references_and_audits_change(client) -> None:
    _ref_schema(client, "set_null")
    company = insert_record(client, "companies", {"title": "Компания"}).json()
    deal = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"]},
    ).json()
    response = client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    )
    assert response.status_code == 204
    fetched = client.get(
        f"/api/collections/deals/records/{deal['id']}",
        headers=agent_headers(),
    ).json()
    assert "company" not in fetched["data"]
    assert list_records(client, "companies")["total"] == 0
    entries = audit_entries(client, operation="record.update")
    assert entries
    assert entries[0]["target"] == f"collection:deals:record:{deal['id']}"
    assert entries[0]["details"]["reason"] == "on_delete:set_null"
    assert entries[0]["details"]["before"] == {"company": company["id"]}
    assert "company" not in entries[0]["details"]["after"]
    versions = client.get(
        f"/api/collections/deals/records/{deal['id']}/versions",
        headers=agent_headers(),
    ).json()
    assert versions["items"][0]["operation"] == "update"
    assert versions["items"][0]["before"]["company"] == company["id"]
    assert "company" not in versions["items"][0]["after"]


def test_cascade_soft_deletes_related_records_in_one_transaction(client) -> None:
    _ref_schema(client, "cascade")
    make_collection(
        client,
        slug="tasks",
        name="Задачи",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "deal",
                "label": "Сделка",
                "type": "ref",
                "config": {"target": "deals", "on_delete": "cascade"},
            },
        ],
    )
    company = insert_record(client, "companies", {"title": "Компания"}).json()
    deal = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"]},
    ).json()
    task = insert_record(
        client,
        "tasks",
        {"title": "Задача", "deal": deal["id"]},
    ).json()
    response = client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    )
    assert response.status_code == 204
    assert list_records(client, "companies")["total"] == 0
    assert list_records(client, "deals")["total"] == 0
    assert list_records(client, "tasks")["total"] == 0
    assert list_records(client, "companies", params={"trash": "true"})["total"] == 1
    assert list_records(client, "deals", params={"trash": "true"})["total"] == 1
    assert list_records(client, "tasks", params={"trash": "true"})["total"] == 1

    entries = audit_entries(client, operation="record.delete")
    targets = {entry["target"] for entry in entries}
    assert {
        f"collection:companies:record:{company['id']}",
        f"collection:deals:record:{deal['id']}",
        f"collection:tasks:record:{task['id']}",
    } <= targets
    deal_entry = next(
        entry for entry in entries if entry["target"] == f"collection:deals:record:{deal['id']}"
    )
    assert deal_entry["details"]["cascade_from"] == {
        "collection": "companies",
        "record_id": company["id"],
    }
    versions = client.get(
        f"/api/collections/tasks/records/{task['id']}/versions",
        headers=agent_headers(),
    ).json()
    assert versions["items"][0]["operation"] == "delete"


def test_cascade_is_blocked_by_restrict_reference(client) -> None:
    _ref_schema(client, "cascade")
    make_collection(
        client,
        slug="notes",
        name="Заметки",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "deal",
                "label": "Сделка",
                "type": "ref",
                "config": {"target": "deals", "on_delete": "restrict"},
            },
        ],
    )
    company = insert_record(client, "companies", {"title": "Компания"}).json()
    deal = insert_record(
        client,
        "deals",
        {"title": "Сделка", "company": company["id"]},
    ).json()
    note = insert_record(client, "notes", {"title": "Заметка", "deal": deal["id"]}).json()
    response = client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RECORD_IN_USE"
    assert response.json()["error"]["details"]["record_ids"] == [note["id"]]
    assert list_records(client, "companies")["total"] == 1
    assert list_records(client, "deals")["total"] == 1
    assert list_records(client, "notes")["total"] == 1


def test_ref_many_set_null_and_cascade_rules(client) -> None:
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
            {
                "key": "tags",
                "label": "Теги",
                "type": "ref_many",
                "config": {"target": "tags", "on_delete": "set_null"},
            },
        ],
    )
    make_collection(
        client,
        slug="projects",
        name="Проекты",
        fields=[
            {"key": "title", "label": "Название", "type": "text"},
            {
                "key": "companies",
                "label": "Компании",
                "type": "ref_many",
                "config": {"target": "companies", "on_delete": "cascade"},
            },
        ],
    )
    first_tag = insert_record(client, "tags", {"name": "Первый"}).json()
    second_tag = insert_record(client, "tags", {"name": "Второй"}).json()
    company = insert_record(
        client,
        "companies",
        {"title": "Компания", "tags": [first_tag["id"], second_tag["id"]]},
    ).json()
    project = insert_record(
        client,
        "projects",
        {"title": "Проект", "companies": [company["id"]]},
    ).json()

    assert client.delete(
        f"/api/collections/tags/records/{first_tag['id']}",
        headers=agent_headers(),
    ).status_code == 204
    company_data = client.get(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    ).json()["data"]
    assert company_data["tags"] == [second_tag["id"]]

    assert client.delete(
        f"/api/collections/companies/records/{company['id']}",
        headers=agent_headers(),
    ).status_code == 204
    assert list_records(client, "companies")["total"] == 0
    assert list_records(client, "companies", params={"trash": "true"})["total"] == 1
    assert list_records(client, "projects")["total"] == 0
    assert list_records(client, "projects", params={"trash": "true"})["total"] == 1
    assert project["id"]
