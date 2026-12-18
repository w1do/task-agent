from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NotFound
from ..models import Record, RecordVersion
from .audit import Actor


async def latest_version(session: AsyncSession, record_id: int) -> int:
    current = await session.scalar(
        select(func.max(RecordVersion.version)).where(RecordVersion.record_id == record_id),
    )
    return int(current or 0)


async def append_version(
    session: AsyncSession,
    *,
    record: Record,
    operation: str,
    data_before: dict[str, Any] | None,
    data_after: dict[str, Any] | None,
    actor: Actor,
) -> RecordVersion:
    row = RecordVersion(
        record_id=record.id,
        collection_id=record.collection_id,
        version=await latest_version(session, record.id) + 1,
        operation=operation,
        data_before=data_before,
        data_after=data_after,
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
    )
    session.add(row)
    await session.flush()
    return row


async def list_versions(session: AsyncSession, record: Record) -> list[RecordVersion]:
    return list(
        (await session.scalars(
            select(RecordVersion)
            .where(RecordVersion.record_id == record.id)
            .order_by(RecordVersion.version.desc()),
        )).all(),
    )


async def get_version(session: AsyncSession, record: Record, version: int) -> RecordVersion:
    row = await session.scalar(
        select(RecordVersion).where(
            RecordVersion.record_id == record.id,
            RecordVersion.version == version,
        ),
    )
    if row is None:
        raise NotFound(
            f"Версия {version} записи {record.id} не найдена",
            details={"record_id": record.id, "version": version},
        )
    return row


def serialize_version(row: RecordVersion) -> dict[str, Any]:
    return {
        "id": row.id,
        "record_id": row.record_id,
        "collection_id": row.collection_id,
        "version": row.version,
        "operation": row.operation,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "before": row.data_before,
        "after": row.data_after,
    }
