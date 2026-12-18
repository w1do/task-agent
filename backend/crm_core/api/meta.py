from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..config import API_VERSION, CORE_VERSION
from ..modules_registry import serialize_module
from .deps import Ctx

router = APIRouter(tags=["meta"])


@router.get("/api/meta")
def get_meta(ctx: Ctx) -> dict[str, Any]:
    return {
        "core_version": CORE_VERSION,
        "api_version": API_VERSION,
        "status": "ok",
        "enabled_modules": [module.name for module in ctx.app_modules],
        "modules": [serialize_module(module) for module in ctx.app_modules],
    }
