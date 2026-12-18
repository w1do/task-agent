from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.security import Principal

EventHook = Callable[[AsyncSession, AppContext, Principal | None, str, dict[str, Any]], Awaitable[None]]
OutboxPublisher = Callable[
    [AsyncSession, AppContext, Principal | None, str, dict[str, Any]],
    Awaitable[int | None],
]
EventSubscriber = Callable[
    [AsyncSession, AppContext, Principal | None, str, dict[str, Any], int | None],
    Awaitable[None],
]

_HOOKS: list[EventHook] = []
_OUTBOX_PUBLISHERS: list[OutboxPublisher] = []
_SUBSCRIBERS: list[EventSubscriber] = []


def register_event_hook(hook: EventHook) -> None:
    if hook not in _HOOKS:
        _HOOKS.append(hook)


def register_outbox_publisher(publisher: OutboxPublisher) -> None:
    if publisher not in _OUTBOX_PUBLISHERS:
        _OUTBOX_PUBLISHERS.append(publisher)


def register_event_subscriber(subscriber: EventSubscriber) -> None:
    if subscriber not in _SUBSCRIBERS:
        _SUBSCRIBERS.append(subscriber)


async def emit(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal | None,
    name: str,
    payload: dict[str, Any],
) -> int | None:
    event_id: int | None = None
    for publisher in tuple(_OUTBOX_PUBLISHERS):
        published = await publisher(session, ctx, principal, name, payload)
        if published is not None:
            event_id = published
    for hook in tuple(_HOOKS):
        await hook(session, ctx, principal, name, payload)
    for subscriber in tuple(_SUBSCRIBERS):
        await subscriber(session, ctx, principal, name, payload, event_id)
    return event_id
