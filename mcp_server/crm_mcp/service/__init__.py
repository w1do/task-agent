from __future__ import annotations

import httpx
from crm_core.context import AppContext

from ..config import Settings
from ..core_client import CoreClient
from .base import CrmService
from .embedded import EmbeddedCrmService
from .http import HttpCrmService


def build_service(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    core_ctx: AppContext | None = None,
) -> CrmService:
    if settings.mode == "embedded":
        return EmbeddedCrmService(settings, ctx=core_ctx)
    return HttpCrmService(CoreClient(settings, transport=transport))


__all__ = ["CrmService", "build_service"]
