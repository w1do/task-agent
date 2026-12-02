"""Service metadata endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import API_VERSION, CORE_VERSION

router = APIRouter(tags=["meta"])


@router.get("/api/meta")
def get_meta() -> dict[str, str]:
    return {
        "core_version": CORE_VERSION,
        "api_version": API_VERSION,
        "status": "ok",
    }
