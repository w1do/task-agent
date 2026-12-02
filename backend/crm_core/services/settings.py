"""Runtime settings persisted in the ``settings`` table."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..config import API_VERSION, CORE_VERSION
from ..context import AppContext
from ..models import Setting

AUTO_MODE_KEY = "auto_mode"


def get_value(session: Session, key: str, default: Any = None) -> Any:
    row = session.get(Setting, key)
    return row.value if row is not None else default


def set_value(session: Session, key: str, value: Any) -> Setting:
    row = session.get(Setting, key)
    if row is None:
        row = Setting(key=key, value=value)
        session.add(row)
    else:
        row.value = value
    session.flush()
    return row


def get_auto_mode(session: Session, ctx: AppContext) -> bool:
    value = get_value(session, AUTO_MODE_KEY)
    if value is None:
        return ctx.settings.auto_mode
    return bool(value)


def describe(session: Session, ctx: AppContext) -> dict[str, Any]:
    return {
        "auto_mode": get_auto_mode(session, ctx),
        "core_version": CORE_VERSION,
        "api_version": API_VERSION,
    }
