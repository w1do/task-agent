from __future__ import annotations

import pytest
from helpers import agent_headers, audit_entries, make_collection, run_async
from sqlalchemy import delete, select, update

from crm_core.errors import CrmError
from crm_core.models import AuditLog


def test_audit_log_cannot_be_updated_or_deleted(client):
    make_collection(client, slug="deals", name="Сделки")
    ctx = client.app.state.ctx

    async def _check() -> None:
        async with ctx.session_factory() as session:
            entry = (await session.scalars(select(AuditLog))).first()
            assert entry is not None
            with pytest.raises(CrmError):
                await session.execute(
                    update(AuditLog).where(AuditLog.id == entry.id).values(reason="tampered"),
                )
            await session.rollback()

        async with ctx.session_factory() as session:
            with pytest.raises(CrmError):
                await session.execute(delete(AuditLog))
            await session.rollback()

        async with ctx.session_factory() as session:
            entry = (await session.scalars(select(AuditLog))).first()
            entry.reason = "tampered"
            with pytest.raises(CrmError):
                await session.commit()
            await session.rollback()

        async with ctx.session_factory() as session:
            assert (await session.scalars(select(AuditLog))).first().reason != "tampered"

    run_async(_check())


def test_audit_records_successful_and_refused_mutations(client):
    make_collection(client, slug="deals", name="Сделки")
    applied = audit_entries(client, operation="draft.apply")
    assert applied
    assert applied[0]["result"] == "success"
    assert applied[0]["actor_type"] == "agent"
    assert applied[0]["actor_id"] == "agent"
    assert applied[0]["target"] == "draft:1"
    assert applied[0]["details"]["classification"] == "additive"

    response = client.post(
        "/api/collections/deals/records",
        json={"unknown_field": "x"},
        headers=agent_headers(),
    )
    assert response.status_code == 422
    failures = audit_entries(client, result="failure", operation="record.create")
    assert failures
    assert "неизвестное поле" in str(failures[0]["details"])

    by_actor = audit_entries(client, actor_type="agent", limit=2)
    assert len(by_actor) == 2
    assert all(entry["actor_type"] == "agent" for entry in by_actor)


def test_audit_requires_superadmin(client, admin_headers):
    client.post(
        "/api/users",
        json={"email": "worker@example.com", "password": "worker-pass"},
        headers=admin_headers,
    )
    from helpers import login

    response = client.get("/api/audit", headers=login(client, "worker@example.com", "worker-pass"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
