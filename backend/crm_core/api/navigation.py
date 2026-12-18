from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import navigation as navigation_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["navigation"])


@router.get("/api/navigation")
async def get_navigation(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    return await navigation_service.build(session, ctx, principal)
