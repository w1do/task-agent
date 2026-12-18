from __future__ import annotations

import queue
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from .config import Settings, normalize_database_url
from .db import create_async_engine_for_url, create_session_factory
from .fields.registry import ModuleRegistry
from .http_security import InMemoryRateLimiter, RateLimiter

if TYPE_CHECKING:
    from .modules_registry import ModuleSpec


@dataclass
class AppContext:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    registry: ModuleRegistry
    rate_limiter: RateLimiter = field(default_factory=InMemoryRateLimiter)
    migration_queue: queue.Queue[int] = field(default_factory=queue.Queue)
    app_modules: tuple[ModuleSpec, ...] = ()

    @classmethod
    def build(cls, settings: Settings) -> AppContext:
        engine = create_async_engine_for_url(normalize_database_url(settings.database_url))
        return cls(
            settings=settings,
            engine=engine,
            session_factory=create_session_factory(engine),
            registry=ModuleRegistry(),
        )
