from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import API_VERSION, CORE_VERSION
from ..context import AppContext
from ..models import Setting

AUTO_MODE_KEY = "auto_mode"
LOCALE_KEY = "locale"


async def get_value(session: AsyncSession, key: str, default: Any = None) -> Any:
    row = await session.scalar(select(Setting).where(Setting.key == key))
    return row.value if row is not None else default


async def set_value(session: AsyncSession, key: str, value: Any) -> Setting:
    row = await session.scalar(select(Setting).where(Setting.key == key))
    if row is None:
        row = Setting(key=key, value=value)
        session.add(row)
    else:
        row.value = value
    await session.flush()
    return row


async def get_auto_mode(session: AsyncSession, ctx: AppContext) -> bool:
    value = await get_value(session, AUTO_MODE_KEY)
    if value is None:
        return ctx.settings.auto_mode
    return bool(value)


async def get_locale(session: AsyncSession, ctx: AppContext) -> str:
    from ..i18n import normalize_locale, project_locale

    stored = await project_locale(session)
    normalized = normalize_locale(ctx.settings, stored if isinstance(stored, str) else None)
    if normalized is not None:
        return normalized
    return normalize_locale(ctx.settings, ctx.settings.default_locale) or "ru"


async def describe(session: AsyncSession, ctx: AppContext) -> dict[str, Any]:
    from ..i18n import supported_locales

    return {
        "auto_mode": await get_auto_mode(session, ctx),
        "locale": await get_locale(session, ctx),
        "locales": supported_locales(ctx.settings),
        "core_version": CORE_VERSION,
        "api_version": API_VERSION,
    }
