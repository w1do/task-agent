"""Per-application runtime container (settings, engine, module registry)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings, normalize_database_url
from .db import create_engine_for_url, create_session_factory
from .fields.registry import ModuleRegistry


@dataclass
class AppContext:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    registry: ModuleRegistry

    @classmethod
    def build(cls, settings: Settings) -> AppContext:
        engine = create_engine_for_url(normalize_database_url(settings.database_url))
        return cls(
            settings=settings,
            engine=engine,
            session_factory=create_session_factory(engine),
            registry=ModuleRegistry(),
        )
