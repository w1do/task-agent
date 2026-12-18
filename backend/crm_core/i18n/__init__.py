from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..models import Setting

LOCALE_DIR = Path(__file__).resolve().parent
PROJECT_LOCALE_KEY = "locale"


@lru_cache(maxsize=8)
def catalog(locale: str) -> dict[str, str]:
    path = LOCALE_DIR / f"{locale}.json"
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}
    return {str(key): str(value) for key, value in payload.items()}


def supported_locales(settings: Settings) -> list[str]:
    locales = [item.strip().lower() for item in settings.locales if item.strip()]
    default = settings.default_locale.strip().lower() or "ru"
    if default not in locales:
        locales.insert(0, default)
    return locales


def normalize_locale(settings: Settings, value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip().lower().replace("_", "-")
    locales = supported_locales(settings)
    if candidate in locales:
        return candidate
    base = candidate.split("-", 1)[0]
    if base in locales:
        return base
    return None


def locale_from_accept_language(settings: Settings, header: str | None) -> str | None:
    if not header:
        return None
    for raw in header.split(","):
        token = raw.split(";", 1)[0].strip()
        normalized = normalize_locale(settings, token)
        if normalized is not None:
            return normalized
    return None


def translate(settings: Settings, code: str, locale: str | None, default_message: str) -> str:
    resolved = normalize_locale(settings, locale) or normalize_locale(
        settings,
        settings.default_locale,
    ) or "ru"
    default_locale = normalize_locale(settings, settings.default_locale) or "ru"
    if resolved == default_locale:
        return default_message
    messages = catalog(resolved)
    if code in messages:
        return messages[code]
    fallback = catalog(default_locale)
    return fallback.get(code, default_message)


async def project_locale(session: AsyncSession) -> str | None:
    row = await session.scalar(select(Setting).where(Setting.key == PROJECT_LOCALE_KEY))
    if row is None or not isinstance(row.value, str):
        return None
    return row.value


async def resolve_request_locale(
    request: Request,
    settings: Settings,
    session: AsyncSession | None,
) -> str:
    from_language = locale_from_accept_language(settings, request.headers.get("Accept-Language"))
    if from_language is not None:
        return from_language
    user_locale = getattr(request.state, "user_locale", None)
    normalized_user = normalize_locale(settings, user_locale if isinstance(user_locale, str) else None)
    if normalized_user is not None:
        return normalized_user
    if session is not None:
        project = await project_locale(session)
        normalized_project = normalize_locale(settings, project)
        if normalized_project is not None:
            return normalized_project
    return normalize_locale(settings, settings.default_locale) or "ru"
