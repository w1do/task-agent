from __future__ import annotations

from typing import Any

from helpers import audit_entries, run_async
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.errors import IdempotencyConflict
from crm_core.models import Draft
from crm_core.security import Principal
from crm_core.services import drafts as drafts_service

PRINCIPAL = Principal(actor_type="agent", actor_id="agent", is_superadmin=True)


def _operations(slug: str) -> list[dict[str, Any]]:
    return [
        {
            "op": "create_collection",
            "slug": slug,
            "name": f"Коллекция {slug}",
            "fields": [{"key": "title", "label": "Название", "type": "text"}],
        },
    ]


def _skip_first_lookup_schema(session: AsyncSession) -> Any:
    real_scalar = session.scalar
    state = {"skipped": False}

    async def fake_scalar(statement: Any, *args: Any, **kwargs: Any) -> Any:
        if not state["skipped"]:
            state["skipped"] = True
            return None
        return await real_scalar(statement, *args, **kwargs)

    session.scalar = fake_scalar  # type: ignore[method-assign]
    return real_scalar


def _draft_count(client: Any) -> int:
    ctx = client.app.state.ctx

    async def _count() -> int:
        async with ctx.session_factory() as session:
            return int(await session.scalar(select(func.count()).select_from(Draft)) or 0)

    return run_async(_count())


def test_idempotency_race_integrity_error_returns_existing_draft(client):
    ctx = client.app.state.ctx
    operations = _operations("notes")
    async def _race() -> tuple[int, int]:
        async with ctx.session_factory() as session:
            created = await drafts_service.create_draft(
                session,
                ctx,
                PRINCIPAL,
                operations=operations,
                idempotency_key="race-same-payload",
            )
            created_id = created.id
        async with ctx.session_factory() as session:
            _skip_first_lookup_schema(session)
            raced = await drafts_service.create_draft(
                session,
                ctx,
                PRINCIPAL,
                operations=_operations("notes"),
                idempotency_key="race-same-payload",
            )
            raced_id = raced.id
        return created_id, raced_id

    created_id, raced_id = run_async(_race())
    assert _draft_count(client) == 1
    assert raced_id == created_id
    assert _draft_count(client) == 1


def test_idempotency_race_with_other_payload_raises_conflict_and_audits(client):
    ctx = client.app.state.ctx
    async def _conflict() -> None:
        async with ctx.session_factory() as session:
            await drafts_service.create_draft(
                session,
                ctx,
                PRINCIPAL,
                operations=_operations("notes"),
                idempotency_key="race-other-payload",
            )
        async with ctx.session_factory() as session:
            _skip_first_lookup_schema(session)
            try:
                await drafts_service.create_draft(
                    session,
                    ctx,
                    PRINCIPAL,
                    operations=_operations("tasks"),
                    idempotency_key="race-other-payload",
                )
            except IdempotencyConflict as exc:
                assert exc.code == "IDEMPOTENCY_CONFLICT"
                assert exc.details["idempotency_key"] == "race-other-payload"
            else:
                raise AssertionError("ожидался IDEMPOTENCY_CONFLICT")

    run_async(_conflict())
    assert _draft_count(client) == 1
    failures = audit_entries(client, operation="draft.create", result="failure")
    assert any(entry["details"].get("code") == "IDEMPOTENCY_CONFLICT" for entry in failures)
