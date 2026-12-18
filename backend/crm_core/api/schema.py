from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..services import access, schema_gen
from ..services import drafts as drafts_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import SchemaGeneratePayload

router = APIRouter(tags=["schema"], prefix="/api/schema")


@router.post("/generate", status_code=201)
async def generate_schema(
    payload: SchemaGeneratePayload,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    await access.require_superadmin(ctx, principal, operation="schema.generate")
    draft = await schema_gen.generate_draft(
        session,
        ctx,
        principal,
        payload.prompt,
        idempotency_key=payload.idempotency_key,
    )
    preview = (await drafts_service.build_preview(session, ctx, draft)).to_dict()
    return {"draft": drafts_service.serialize_draft(draft), "preview": preview}
