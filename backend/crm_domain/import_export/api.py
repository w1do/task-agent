from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Body, File, Form, Query, Response, UploadFile
from fastapi.responses import StreamingResponse

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_core.errors import ValidationError
from crm_core.services import audit
from crm_domain.import_export import service as import_service

router = APIRouter(tags=["crm-import-export"], prefix="/api/crm")


def _parse_mapping(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            "Маппинг колонок должен быть JSON-объектом",
            details={"field": "mapping"},
        ) from exc
    if not isinstance(parsed, dict):
        raise ValidationError("Маппинг колонок должен быть JSON-объектом", details={"field": "mapping"})
    return parsed


def _parse_options(mode: str | None, upsert_key: str | None, dry_run: bool) -> dict[str, Any]:
    options: dict[str, Any] = {"dry_run": dry_run}
    if mode is not None:
        options["mode"] = mode
    if upsert_key is not None:
        options["upsert_key"] = upsert_key
    return options


@router.post("/imports", status_code=201)
async def start_import(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()] = "{}",
    mode: Annotated[str | None, Form()] = None,
    upsert_key: Annotated[str | None, Form()] = None,
    dry_run: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    data = await file.read()
    return await import_service.start_import(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        filename=file.filename,
        data=data,
        mapping=_parse_mapping(mapping),
        options=_parse_options(mode, upsert_key, dry_run),
    )


@router.post("/imports/base64", status_code=201)
async def start_import_base64(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    raw_entity_type = payload.get("entity_type")
    if not isinstance(raw_entity_type, str):
        raise ValidationError("Поле entity_type обязательно", details={"field": "entity_type"})
    raw_content = payload.get("content_base64")
    if not isinstance(raw_content, str):
        raise ValidationError("Поле content_base64 обязательно", details={"field": "content_base64"})
    try:
        data = base64.b64decode(raw_content, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError("Некорректный content_base64", details={"field": "content_base64"}) from exc
    raw_mapping = payload.get("mapping")
    if not isinstance(raw_mapping, dict):
        raise ValidationError("Поле mapping обязательно", details={"field": "mapping"})
    raw_filename = payload.get("filename")
    raw_mode = payload.get("mode")
    raw_upsert_key = payload.get("upsert_key")
    options: dict[str, Any] = {"dry_run": bool(payload.get("dry_run", False))}
    if isinstance(raw_mode, str):
        options["mode"] = raw_mode
    if isinstance(raw_upsert_key, str):
        options["upsert_key"] = raw_upsert_key
    return await import_service.start_import(
        session,
        ctx,
        principal,
        entity_type=raw_entity_type,
        filename=raw_filename if isinstance(raw_filename, str) else None,
        data=data,
        mapping=raw_mapping,
        options=options,
    )


@router.get("/imports")
async def list_imports(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await import_service.list_imports(
        session,
        ctx,
        principal,
        cursor=cursor,
        limit=limit,
    )


@router.get("/imports/{import_id}")
async def import_status(
    import_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await import_service.import_status(session, ctx, principal, import_id)


def _filters(
    q: str | None,
    owner: str | None,
    tag: str | None,
    company_id: int | None,
    contact_id: int | None,
    pipeline_id: int | None,
    stage_id: int | None,
    status: str | None,
) -> dict[str, Any]:
    return {
        "q": q,
        "owner": owner,
        "tag": tag,
        "company_id": company_id,
        "contact_id": contact_id,
        "pipeline_id": pipeline_id,
        "stage_id": stage_id,
        "status": status,
    }


@router.get("/export")
async def export_records(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    entity_type: str,
    format: str = Query("csv"),
    q: str | None = None,
    owner: str | None = None,
    tag: str | None = None,
    company_id: int | None = None,
    contact_id: int | None = None,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    status: str | None = None,
) -> Response:
    filters = _filters(
        q,
        owner,
        tag,
        company_id,
        contact_id,
        pipeline_id,
        stage_id,
        status,
    )
    if format not in import_service.EXPORT_FORMATS:
        raise ValidationError(
            "Недопустимый формат экспорта",
            details={"format": format, "available": sorted(import_service.EXPORT_FORMATS)},
        )
    if format == "xlsx":
        exported = await import_service.export_records(
            session,
            ctx,
            principal,
            entity_type=entity_type,
            export_format="xlsx",
            filters=filters,
        )
        content = base64.b64decode(exported["content_base64"])
        return Response(
            content=content,
            media_type=str(exported["content_type"]),
            headers={
                "Content-Disposition": f"attachment; filename={exported['filename']}",
                "X-Content-Type-Options": "nosniff",
            },
        )
    rows = await import_service.collect_export_rows(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        filters=filters,
    )
    columns = import_service.export_columns(entity_type)
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.export",
        target=f"crm_export:{entity_type}",
        details={"format": "csv", "rows": len(rows), "filters": filters},
    )
    await session.commit()

    def stream() -> Iterator[str]:
        yield from import_service.build_csv_lines(rows, columns)

    filename = import_service.export_filename(entity_type, "csv")
    return StreamingResponse(
        stream(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )
