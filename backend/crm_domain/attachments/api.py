from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Body, File, Form, Response, UploadFile

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_core.errors import ValidationError
from crm_domain.attachments import service as attachments_service

router = APIRouter(tags=["crm-attachments"], prefix="/api/crm")


@router.post("/attachments", status_code=201)
async def upload_attachment(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: Annotated[str, Form()],
    entity_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    content = await file.read()
    return await attachments_service.upload_attachment(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=file.filename,
        content_type=file.content_type,
        data=content,
    )


@router.post("/attachments/base64", status_code=201)
async def upload_attachment_base64(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    raw = payload.get("content_base64")
    if not isinstance(raw, str):
        raise ValidationError(
            "Поле content_base64 обязательно",
            details={"field": "content_base64"},
        )
    try:
        content = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError(
            "Некорректный content_base64",
            details={"field": "content_base64"},
        ) from exc
    raw_entity_id = payload.get("entity_id")
    if not isinstance(raw_entity_id, int) or isinstance(raw_entity_id, bool):
        raise ValidationError(
            "Поле entity_id должно быть целым числом",
            details={"field": "entity_id"},
        )
    raw_entity_type = payload.get("entity_type")
    if not isinstance(raw_entity_type, str):
        raise ValidationError(
            "Поле entity_type обязательно",
            details={"field": "entity_type"},
        )
    raw_filename = payload.get("filename")
    raw_content_type = payload.get("content_type")
    return await attachments_service.upload_attachment(
        session,
        ctx,
        principal,
        entity_type=raw_entity_type,
        entity_id=raw_entity_id,
        filename=raw_filename if isinstance(raw_filename, str) else None,
        content_type=raw_content_type if isinstance(raw_content_type, str) else None,
        data=content,
    )


@router.get("/attachments")
async def list_attachments(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: str,
    entity_id: int,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await attachments_service.list_attachments(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        entity_id=entity_id,
        cursor=cursor,
        limit=limit,
    )


@router.delete("/attachments/{attachment_id}")
async def delete_attachment(
    attachment_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await attachments_service.delete_attachment(
        session,
        ctx,
        principal,
        attachment_id,
    )


@router.post("/attachments/{attachment_id}/download-link")
async def create_download_link(
    attachment_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await attachments_service.create_download_link(
        session,
        ctx,
        principal,
        attachment_id,
    )


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    token: str | None = None,
) -> Response:
    attachment, content = await attachments_service.read_attachment_content(
        session,
        ctx,
        principal,
        attachment_id,
        token=token,
    )
    encoded = quote(attachment.filename)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=content, media_type=attachment.content_type, headers=headers)
