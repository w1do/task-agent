"""Navigation endpoint built from metadata."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import navigation as navigation_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["navigation"])


@router.get("/api/navigation")
def get_navigation(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    return navigation_service.build(session, ctx, principal)
