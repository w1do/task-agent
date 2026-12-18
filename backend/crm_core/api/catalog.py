from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from ..services import catalog as catalog_service
from .deps import Ctx, PrincipalDep, SessionDep

router = APIRouter(tags=["catalog"])


@router.get("/api/catalog")
async def get_catalog(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    return await catalog_service.build_catalog(session, ctx, principal)


@router.get("/api/catalog.md", response_class=PlainTextResponse)
async def get_catalog_markdown(ctx: Ctx, session: SessionDep, principal: PrincipalDep) -> PlainTextResponse:
    catalog = await catalog_service.build_catalog(session, ctx, principal)
    return PlainTextResponse(
        catalog_service.render_markdown(catalog),
        media_type="text/markdown; charset=utf-8",
    )
