from __future__ import annotations

from helpers import (
    apply_draft,
    audit_entries,
    collection_schema,
    create_draft,
    insert_record,
    list_records,
    make_collection,
    run_async,
)
from sqlalchemy import select

from crm_core.models import DataSnapshot
from crm_core.services import drafts as drafts_service


def _snapshots(client) -> list[DataSnapshot]:
    ctx = client.app.state.ctx

    async def _load() -> list[DataSnapshot]:
        async with ctx.session_factory() as session:
            return list((await session.scalars(
                select(DataSnapshot).order_by(DataSnapshot.id),
            )).all())

    return run_async(_load())


def test_field_remove_stores_snapshot_and_writes_audit(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "comment", "label": "Комментарий", "type": "text"},
        ],
    )
    assert insert_record(
        client,
        "deals",
        {"title": "Сделка А", "comment": "важное"},
    ).status_code == 201
    assert insert_record(client, "deals", {"title": "Сделка Б"}).status_code == 201

    draft = create_draft(client, [{"op": "remove_field", "slug": "deals", "key": "comment"}])
    denied = apply_draft(client, draft["id"])
    assert denied.status_code == 409
    assert _snapshots(client) == []

    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    snapshots = _snapshots(client)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.collection_slug == "deals"
    assert snapshot.version == 1
    assert snapshot.draft_id == draft["id"]
    assert snapshot.operation == "field.remove"
    assert snapshot.collection_id is not None
    assert snapshot.collection_version_id is not None
    assert len(snapshot.records) == 2
    assert snapshot.records[0]["data"] == {"title": "Сделка А", "comment": "важное"}
    assert snapshot.records[1]["data"] == {"title": "Сделка Б"}

    entries = audit_entries(client, operation="field.remove")
    assert len(entries) == 1
    assert entries[0]["target"] == "collection:deals:field:comment"
    assert entries[0]["details"]["records_affected"] == 1
    assert entries[0]["details"]["records_with_values"] == 1
    assert entries[0]["details"]["draft_id"] == draft["id"]

    records = list_records(client, "deals")["items"]
    assert all("comment" not in record["data"] for record in records)
    assert "comment" not in [field["key"] for field in collection_schema(client, "deals")["fields"]]


def test_type_change_stores_snapshot_before_migration(client):
    make_collection(
        client,
        slug="deals",
        name="Сделки",
        fields=[{"key": "amount", "label": "Сумма", "type": "text"}],
    )
    assert insert_record(client, "deals", {"amount": "10"}).status_code == 201
    assert insert_record(client, "deals", {"amount": "20"}).status_code == 201

    draft = create_draft(
        client,
        [{"op": "update_field", "slug": "deals", "key": "amount", "type": "number"}],
    )
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    snapshots = _snapshots(client)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.operation == "field.type_change"
    assert snapshot.version == 1
    assert snapshot.draft_id == draft["id"]
    assert [entry["data"]["amount"] for entry in snapshot.records] == ["10", "20"]

    entries = audit_entries(client, operation="field.type_change")
    assert len(entries) == 1
    assert entries[0]["target"] == "collection:deals:field:amount"
    assert entries[0]["details"]["from"] == "text"
    assert entries[0]["details"]["to"] == "number"
    assert entries[0]["details"]["migrated"] == 2
    assert entries[0]["details"]["values_reset"] == 0


def test_collection_delete_stores_snapshot_with_records(client):
    make_collection(client, slug="deals", name="Сделки")
    assert insert_record(client, "deals", {"title": "Сделка"}).status_code == 201
    draft = create_draft(client, [{"op": "delete_collection", "slug": "deals"}])
    applied = apply_draft(client, draft["id"], confirm=True)
    assert applied.status_code == 200, applied.text
    snapshots = _snapshots(client)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.collection_slug == "deals"
    assert snapshot.version == 1
    assert snapshot.operation == "collection.delete"
    assert snapshot.records[0]["data"] == {"title": "Сделка"}


def test_failed_destructive_apply_keeps_snapshot_and_audits_failure(client, monkeypatch):
    make_collection(client, slug="deals", name="Сделки")
    assert insert_record(client, "deals", {"title": "Сделка"}).status_code == 201
    draft = create_draft(client, [{"op": "delete_collection", "slug": "deals"}])

    def _fail(*_args, **_kwargs):
        raise RuntimeError("сбой применения")

    monkeypatch.setattr(drafts_service, "_persist", _fail)
    response = apply_draft(client, draft["id"], confirm=True)
    assert response.status_code == 500

    snapshots = _snapshots(client)
    assert len(snapshots) == 1
    assert snapshots[0].records[0]["data"] == {"title": "Сделка"}
    failures = audit_entries(client, operation="draft.apply", result="failure")
    assert any(entry["details"].get("code") == "INTERNAL_ERROR" for entry in failures)
    assert collection_schema(client, "deals")["slug"] == "deals"
