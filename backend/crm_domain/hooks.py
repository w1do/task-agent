from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext

DeleteGuard = Callable[[AsyncSession, AppContext, str, int], Awaitable[None]]

_GUARDS: list[DeleteGuard] = []


def register_delete_guard(guard: DeleteGuard) -> None:
    if guard not in _GUARDS:
        _GUARDS.append(guard)


async def check_delete_guards(
    session: AsyncSession,
    ctx: AppContext,
    entity_type: str,
    entity_id: int,
) -> None:
    for guard in tuple(_GUARDS):
        await guard(session, ctx, entity_type, entity_id)
