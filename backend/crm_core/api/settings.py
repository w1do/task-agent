from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import access, audit
from ..services import settings as settings_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import SettingsPayload

router = APIRouter(tags=["settings"], prefix="/api/settings")


@router.get("")
async def get_settings(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    return await settings_service.describe(session, ctx)


@router.put("")
async def update_settings(
    payload: SettingsPayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="settings.update")
    if payload.auto_mode is not None:
        previous = await settings_service.get_auto_mode(session, ctx)
        await settings_service.set_value(session, settings_service.AUTO_MODE_KEY, bool(payload.auto_mode))
        audit.record(
            session,
            actor=principal.actor,
            operation="settings.update",
            target="settings:auto_mode",
            details={"from": previous, "to": bool(payload.auto_mode)},
        )
    if payload.locale is not None:
        from ..errors import ValidationError
        from ..i18n import normalize_locale

        resolved = normalize_locale(ctx.settings, payload.locale)
        if resolved is None:
            raise ValidationError(
                "Недопустимая локаль проекта",
                details={"locale": payload.locale, "available": sorted(ctx.settings.locales)},
            )
        previous_locale = await settings_service.get_locale(session, ctx)
        await settings_service.set_value(session, settings_service.LOCALE_KEY, resolved)
        audit.record(
            session,
            actor=principal.actor,
            operation="settings.update",
            target="settings:locale",
            details={"from": previous_locale, "to": resolved},
        )
    await session.commit()
    return await settings_service.describe(session, ctx)
