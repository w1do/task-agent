from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..errors import ValidationError
from ..services import access
from ..services import migrations as migrations_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["migrations"])

JOB_STATUSES = {"pending", "running", "completed", "failed"}
MAX_LIMIT = 200


@router.get("/api/migrations")
async def list_migrations(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    status: str | None = None,
    collection: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="migration.list")
    if status is not None and status not in JOB_STATUSES:
        raise ValidationError(
            f"Неизвестный статус миграции «{status}»",
            details={"status": status, "available": sorted(JOB_STATUSES)},
        )
    bounded_limit = min(max(limit, 1), MAX_LIMIT)
    bounded_offset = max(offset, 0)
    rows, total = await migrations_service.list_jobs(
        session,
        status=status,
        collection_slug=collection,
        limit=bounded_limit,
        offset=bounded_offset,
    )
    return {
        "items": [migrations_service.serialize_job(job) for job in rows],
        "total": total,
        "limit": bounded_limit,
        "offset": bounded_offset,
    }
