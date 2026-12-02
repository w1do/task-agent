"""Runtime settings endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from ..services import access, audit
from ..services import settings as settings_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import SettingsPayload

router = APIRouter(tags=["settings"], prefix="/api/settings")


@router.get("")
def get_settings(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict:
    return settings_service.describe(session, ctx)


@router.put("")
def update_settings(
    payload: SettingsPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict:
    access.require_superadmin(ctx, principal, operation="settings.update")
    if payload.auto_mode is not None:
        previous = settings_service.get_auto_mode(session, ctx)
        settings_service.set_value(session, settings_service.AUTO_MODE_KEY, bool(payload.auto_mode))
        audit.record(
            session,
            actor=principal.actor,
            operation="settings.update",
            target="settings:auto_mode",
            details={"from": previous, "to": bool(payload.auto_mode)},
        )
    session.commit()
    return settings_service.describe(session, ctx)
