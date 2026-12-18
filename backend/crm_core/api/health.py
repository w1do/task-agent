from __future__ import annotations

from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from ..config import BACKEND_DIR
from ..errors import error_body
from ..logging import current_trace_id
from .deps import Ctx

router = APIRouter(tags=["health"])


def _migration_head() -> str | None:
    config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_current_head()


def _current_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


async def _read_migration_state(engine: AsyncEngine) -> tuple[str | None, str | None]:
    head = _migration_head()
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
        current = await connection.run_sync(_current_revision)
    return current, head


@router.get("/health")
def get_health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def get_ready(ctx: Ctx) -> Response:
    try:
        current, head = await _read_migration_state(ctx.engine)
    except Exception:
        return JSONResponse(
            error_body("not_ready", "База данных недоступна", {}, current_trace_id()),
            status_code=503,
        )
    if current != head:
        return JSONResponse(
            error_body(
                "not_ready",
                "Миграции не применены до head",
                {"current": current, "head": head},
                current_trace_id(),
            ),
            status_code=503,
        )
    return JSONResponse({"status": "ready"})
