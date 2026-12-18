from __future__ import annotations

import json

from helpers import (
    FIELD_MODULES_DIR,
    agent_headers,
    apply_draft,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    run_async,
)
from sqlalchemy import select

from crm_core.cli import main as cli_main
from crm_core.config import get_settings
from crm_core.models import Record
from crm_core.services import records as records_service


def _set_record_version(client, record_id: int, version: int) -> None:
    ctx = client.app.state.ctx

    async def _set() -> None:
        async with ctx.session_factory() as session:
            record = await session.get(Record, record_id)
            assert record is not None
            record.schema_version = version
            await session.commit()

    run_async(_set())


def test_record_schema_version_filled_on_create_update_and_schema_apply(client):
    make_collection(client, slug="deals", name="Сделки")
    created = insert_record(client, "deals", {"title": "Сделка"})
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["schema_version"] == 1

    addition = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"}],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    assert collection_schema(client, "deals")["schema_version"] == 2

    fetched = client.get(
        f"/api/collections/deals/records/{record['id']}",
        headers=agent_headers(),
    ).json()
    assert fetched["schema_version"] == 2

    patched = client.patch(
        f"/api/collections/deals/records/{record['id']}",
        json={"amount": 10},
        headers=agent_headers(),
    )
    assert patched.status_code == 200
    assert patched.json()["schema_version"] == 2


def test_migrate_records_service_updates_stale_versions(client):
    make_collection(client, slug="deals", name="Сделки")
    make_collection(client, slug="clients", name="Клиенты")
    deal = insert_record(client, "deals", {"title": "Сделка"}).json()
    client_record = insert_record(client, "clients", {"title": "Клиент"}).json()
    addition = create_draft(
        client,
        [
            {"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"},
            {"op": "add_field", "slug": "clients", "key": "email", "label": "Email", "type": "text"},
        ],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    _set_record_version(client, deal["id"], 1)
    _set_record_version(client, client_record["id"], 1)

    ctx = client.app.state.ctx

    async def _migrate() -> tuple[dict, dict]:
        async with ctx.session_factory() as session:
            only_deals = await records_service.migrate_records(session, "deals")
        async with ctx.session_factory() as session:
            deal_row = await session.scalar(select(Record).where(Record.id == deal["id"]))
            client_row = await session.scalar(
                select(Record).where(Record.id == client_record["id"]),
            )
            assert deal_row is not None and deal_row.schema_version == 2
            assert client_row is not None and client_row.schema_version == 1
            all_collections = await records_service.migrate_records(session)
        return only_deals, all_collections

    only_deals, all_collections = run_async(_migrate())
    assert only_deals["migrated"] == 1
    assert only_deals["collections"][0]["slug"] == "deals"
    assert only_deals["collections"][0]["schema_version"] == 2
    assert all_collections["migrated"] == 1
    assert {item["slug"] for item in all_collections["collections"]} == {"deals", "clients"}
    rows = list_records(client, "clients")["items"]
    assert rows[0]["schema_version"] == 2


def test_cli_records_migrate_command(client, tmp_path, monkeypatch, capsys):
    make_collection(client, slug="deals", name="Сделки")
    record = insert_record(client, "deals", {"title": "Сделка"}).json()
    addition = create_draft(
        client,
        [{"op": "add_field", "slug": "deals", "key": "amount", "label": "Сумма", "type": "number"}],
    )
    assert apply_draft(client, addition["id"]).status_code == 200
    _set_record_version(client, record["id"], 1)

    settings = client.app.state.ctx.settings
    monkeypatch.setenv("DATABASE_URL", settings.database_url)
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(FIELD_MODULES_DIR))
    get_settings.cache_clear()
    try:
        assert cli_main(["records", "migrate", "--collection", "deals"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["migrated"] == 1
        assert payload["collections"][0]["slug"] == "deals"
        assert cli_main(["records", "migrate", "--collection", "missing"]) == 1
    finally:
        get_settings.cache_clear()

    fetched = client.get(
        f"/api/collections/deals/records/{record['id']}",
        headers=agent_headers(),
    ).json()
    assert fetched["schema_version"] == 2
