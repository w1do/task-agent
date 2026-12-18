from __future__ import annotations

import base64
import csv
import io
import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import CrmError, NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import set_session_tenant
from crm_domain.common import iso, paginate
from crm_domain.contacts import service as contacts_service
from crm_domain.contacts.models import Company, Contact
from crm_domain.deals import service as deals_service
from crm_domain.deals.models import Deal
from crm_domain.import_export.models import ImportJob
from crm_domain.task_queue import service as queue_service

IMPORT_JOB_KIND = "crm.import.process"
ENTITY_TYPES = frozenset({"contact", "company", "deal"})
UPSERT_KEYS = frozenset({"email", "phone", "external_id"})
EXPORT_FORMATS = frozenset({"csv", "xlsx"})
MAX_REPORTED_ERRORS = 1000
INT_FIELDS = frozenset(
    {
        "company_id",
        "contact_id",
        "pipeline_id",
        "stage_id",
        "amount",
        "amount_minor",
    },
)
CONTACT_IMPORT_FIELDS = contacts_service.CONTACT_FIELDS
COMPANY_IMPORT_FIELDS = contacts_service.COMPANY_FIELDS
DEAL_IMPORT_FIELDS = deals_service.DEAL_FIELDS
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _allowed_fields(entity_type: str) -> frozenset[str]:
    if entity_type == "contact":
        return CONTACT_IMPORT_FIELDS
    if entity_type == "company":
        return COMPANY_IMPORT_FIELDS
    return DEAL_IMPORT_FIELDS


def _validate_entity_type(entity_type: str) -> None:
    if entity_type not in ENTITY_TYPES:
        raise ValidationError(
            "Неизвестный тип сущности импорта",
            details={"entity_type": entity_type, "available": sorted(ENTITY_TYPES)},
        )


def _parse_mapping(entity_type: str, mapping: Any) -> dict[str, str]:
    if not isinstance(mapping, dict):
        raise ValidationError("Маппинг колонок должен быть объектом", details={"field": "mapping"})
    allowed = _allowed_fields(entity_type)
    result: dict[str, str] = {}
    for raw_column, raw_field in mapping.items():
        if not isinstance(raw_column, str) or not isinstance(raw_field, str):
            raise ValidationError(
                "Маппинг колонок должен быть объектом строк",
                details={"field": "mapping"},
            )
        column = raw_column.strip()
        field = raw_field.strip()
        if not column or not field:
            continue
        if field not in allowed:
            raise ValidationError(
                f"Поле «{field}» нельзя импортировать",
                details={"field": field, "available": sorted(allowed)},
            )
        result[column] = field
    if not result:
        raise ValidationError("Укажите маппинг колонок", details={"field": "mapping"})
    return result


def _parse_options(options: Any) -> dict[str, Any]:
    if options is None:
        return {}
    if not isinstance(options, dict):
        raise ValidationError("Параметры импорта должны быть объектом", details={"field": "options"})
    upsert_key = options.get("upsert_key")
    if upsert_key is not None and upsert_key not in UPSERT_KEYS:
        raise ValidationError(
            "Недопустимый ключ обновления",
            details={"upsert_key": upsert_key, "available": sorted(UPSERT_KEYS)},
        )
    mode = options.get("mode", "upsert" if upsert_key else "create")
    if mode not in {"create", "upsert"}:
        raise ValidationError(
            "Недопустимый режим импорта",
            details={"mode": mode, "available": ["create", "upsert"]},
        )
    return {
        "mode": mode,
        "upsert_key": upsert_key,
        "dry_run": bool(options.get("dry_run", False)),
    }


def _serialize_job(job: ImportJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "entity_type": job.entity_type,
        "filename": job.filename,
        "status": job.status,
        "total_rows": job.total_rows,
        "processed_rows": job.processed_rows,
        "created_rows": job.created_rows,
        "updated_rows": job.updated_rows,
        "skipped_rows": job.skipped_rows,
        "errors": list(job.errors or []),
        "dry_run": bool((job.options or {}).get("dry_run", False)),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "created_at": iso(job.created_at),
    }


def _report(
    job: ImportJob | None,
    *,
    entity_type: str,
    dry_run: bool,
    total_rows: int,
    errors: list[dict[str, Any]],
    created: int = 0,
    updated: int = 0,
    skipped: int = 0,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": job.id if job is not None else None,
        "import_id": job.id if job is not None else None,
        "entity_type": entity_type,
        "status": job.status if job is not None else "completed",
        "dry_run": dry_run,
        "total_rows": total_rows,
        "processed_rows": total_rows,
        "created_rows": created,
        "updated_rows": updated,
        "skipped_rows": skipped,
        "errors": errors,
    }
    return payload


def parse_import_file(data: bytes, filename: str | None) -> tuple[list[str], list[list[str]]]:
    extension = Path(filename or "").suffix.lower().lstrip(".")
    if extension not in {"csv", "xlsx"}:
        raise ValidationError(
            "Поддерживаются только CSV и XLSX",
            details={"filename": filename, "available": ["csv", "xlsx"]},
        )
    if extension == "csv":
        text = _decode_text(data)
        if not text.strip():
            raise ValidationError("Файл импорта пуст", details={"filename": filename})
        delimiter = _detect_delimiter(text)
        parsed = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    else:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            sheet = workbook.active
            parsed = [
                ["" if value is None else str(value) for value in row]
                for row in sheet.iter_rows(values_only=True)
            ]
        finally:
            workbook.close()
    if not parsed:
        raise ValidationError("Файл импорта пуст", details={"filename": filename})
    headers = [str(value).strip() for value in parsed[0]]
    if not any(headers):
        raise ValidationError("В файле нет заголовков колонок", details={"filename": filename})
    rows = [row for row in parsed[1:] if any(str(value).strip() for value in row)]
    return headers, [[str(value).strip() for value in row] for row in rows]


def _decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise ValidationError("Файл импорта не похож на CSV в UTF-8", details={}) from exc


def _detect_delimiter(text: str) -> str:
    sample = text[:4096]
    candidates = [",", ";", "\t"]
    counts = {candidate: sample.count(candidate) for candidate in candidates}
    return max(candidates, key=lambda candidate: counts[candidate])


def _convert_value(field: str, raw: str) -> Any:
    if field in INT_FIELDS:
        cleaned = raw.replace(" ", "").replace("\u00a0", "")
        try:
            return int(float(cleaned)) if "." in cleaned else int(cleaned)
        except ValueError as exc:
            raise ValidationError(
                f"Поле «{field}» должно быть целым числом",
                details={"field": field, "value": raw},
            ) from exc
    if field == "tags":
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValidationError("Теги должны быть списком", details={"field": "tags"}) from exc
            if not isinstance(parsed, list):
                raise ValidationError("Теги должны быть списком", details={"field": "tags"})
            return [str(item).strip() for item in parsed if str(item).strip()]
        parts = [part.strip() for part in raw.replace(";", ",").split(",")]
        return [part for part in parts if part]
    if field == "custom_fields":
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                "custom_fields должен быть JSON-объектом",
                details={"field": "custom_fields"},
            ) from exc
        if not isinstance(parsed, dict):
            raise ValidationError(
                "custom_fields должен быть JSON-объектом",
                details={"field": "custom_fields"},
            )
        return parsed
    return raw


def _row_payload(
    headers: list[str],
    row: list[str],
    mapping: dict[str, str],
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for index, header in enumerate(headers):
        field = mapping.get(header)
        if field is None or index >= len(row):
            continue
        raw = row[index].strip()
        if not raw:
            continue
        payload[field] = _convert_value(field, raw)
    return payload


def _validate_payload(entity_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    if entity_type == "company":
        from crm_domain.contacts.service import _apply_company_values

        _apply_company_values(Company(tenant_id=1), payload, creating=True)
    elif entity_type == "deal":
        from crm_domain.deals.service import _apply_deal_values

        _apply_deal_values(Deal(tenant_id=1), payload, creating=True)
    else:
        from crm_domain.contacts.service import _apply_contact_values

        _apply_contact_values(Contact(tenant_id=1), payload, creating=True)
    return payload


def _normalize_phone(value: str) -> str:
    return "".join(character for character in value if character.isdigit())


async def _find_existing(
    session: AsyncSession,
    entity_type: str,
    upsert_key: str,
    payload: dict[str, Any],
) -> Any:
    value = payload.get(upsert_key)
    if value is None or value == "":
        return None
    if entity_type == "contact":
        model: Any = Contact
    elif entity_type == "company":
        model = Company
    else:
        model = Deal
    statement = select(model).where(model.deleted_at.is_(None))
    if upsert_key == "email":
        statement = statement.where(func.lower(model.email) == str(value).strip().lower())
    elif upsert_key == "phone":
        normalized = _normalize_phone(str(value))
        if not normalized:
            return None
        rows = list((await session.scalars(statement)).all())
        for row in rows:
            if row.phone and _normalize_phone(row.phone) == normalized:
                return row
        return None
    else:
        statement = statement.where(model.external_id == value)
    return await session.scalar(statement.limit(1))


async def _apply_row(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    payload: dict[str, Any],
    options: dict[str, Any],
) -> str:
    _validate_payload(entity_type, payload)
    upsert_key = options.get("upsert_key")
    mode = options.get("mode", "create")
    existing = None
    if mode == "upsert" and isinstance(upsert_key, str):
        existing = await _find_existing(session, entity_type, upsert_key, payload)
    if existing is not None:
        update_payload = dict(payload)
        if entity_type == "deal":
            update_payload.pop("pipeline_id", None)
            update_payload.pop("stage_id", None)
        if entity_type == "contact":
            await contacts_service.update_contact(
                session,
                ctx,
                principal,
                existing.id,
                update_payload,
            )
        elif entity_type == "company":
            await contacts_service.update_company(
                session,
                ctx,
                principal,
                existing.id,
                update_payload,
            )
        else:
            await deals_service.update_deal(
                session,
                ctx,
                principal,
                existing.id,
                update_payload,
            )
        return "updated"
    if entity_type == "contact":
        await contacts_service.create_contact(session, ctx, principal, payload)
    elif entity_type == "company":
        await contacts_service.create_company(session, ctx, principal, payload)
    else:
        await deals_service.create_deal(session, ctx, principal, payload)
    return "created"


async def _process_rows(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    entity_type: str,
    headers: list[str],
    rows: list[list[str]],
    mapping: dict[str, str],
    options: dict[str, Any],
) -> dict[str, Any]:
    dry_run = bool(options.get("dry_run", False))
    errors: list[dict[str, Any]] = []
    created = 0
    updated = 0
    skipped = 0
    processed = 0
    for offset, row in enumerate(rows, start=2):
        processed += 1
        try:
            payload = _row_payload(headers, row, mapping)
            if not payload:
                skipped += 1
                continue
            _validate_payload(entity_type, payload)
            if dry_run:
                upsert_key = options.get("upsert_key")
                existing = None
                if options.get("mode") == "upsert" and isinstance(upsert_key, str):
                    existing = await _find_existing(session, entity_type, upsert_key, payload)
                if existing is not None:
                    updated += 1
                else:
                    created += 1
                continue
            outcome = await _apply_row(session, ctx, principal, entity_type, payload, options)
            if outcome == "updated":
                updated += 1
            else:
                created += 1
        except CrmError as exc:
            skipped += 1
            if len(errors) < MAX_REPORTED_ERRORS:
                field = exc.details.get("field") if isinstance(exc.details, dict) else None
                errors.append({"row": offset, "field": field, "reason": exc.message})
        except Exception as exc:
            skipped += 1
            if len(errors) < MAX_REPORTED_ERRORS:
                errors.append({"row": offset, "field": None, "reason": str(exc) or type(exc).__name__})
    return {
        "total_rows": len(rows),
        "processed_rows": processed,
        "created_rows": created,
        "updated_rows": updated,
        "skipped_rows": skipped,
        "errors": errors,
    }


async def start_import(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    filename: str | None,
    data: bytes,
    mapping: Any,
    options: Any = None,
) -> dict[str, Any]:
    _validate_entity_type(entity_type)
    if len(data) > ctx.settings.import_max_bytes:
        raise CrmError(
            "Размер файла импорта превышает лимит",
            code="PAYLOAD_TOO_LARGE",
            details={"size_bytes": len(data), "max_bytes": ctx.settings.import_max_bytes},
        )
    parsed_mapping = _parse_mapping(entity_type, mapping)
    parsed_options = _parse_options(options)
    headers, rows = parse_import_file(data, filename)
    if len(rows) > ctx.settings.import_max_rows:
        raise ValidationError(
            "Слишком много строк импорта",
            details={"rows": len(rows), "max_rows": ctx.settings.import_max_rows},
        )
    missing_columns = sorted(set(parsed_mapping) - set(headers))
    if missing_columns:
        raise ValidationError(
            "В файле нет колонок из маппинга",
            details={"missing_columns": missing_columns, "headers": headers},
        )
    source_data = base64.b64encode(data).decode("ascii")
    job = ImportJob(
        tenant_id=principal.tenant_id,
        entity_type=entity_type,
        filename=filename,
        source_data=source_data,
        mapping=parsed_mapping,
        options=parsed_options,
        status="pending",
        total_rows=len(rows),
        created_by=principal.actor_id,
    )
    session.add(job)
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.import.start",
        target=f"crm_import:{job.id}",
        details={
            "entity_type": entity_type,
            "filename": filename,
            "rows": len(rows),
            "dry_run": parsed_options["dry_run"],
            "mapping": parsed_mapping,
        },
    )
    queued = len(rows) > ctx.settings.import_inline_limit and not parsed_options["dry_run"]
    job_id = job.id
    if queued:
        await queue_service.enqueue(
            session,
            kind=IMPORT_JOB_KIND,
            payload={"import_id": job_id},
            max_attempts=ctx.settings.task_queue_max_attempts,
            tenant_id=principal.tenant_id,
        )
        await session.commit()
        stored = await session.get(ImportJob, job_id)
        return _serialize_job(stored) if stored is not None else {**_serialize_job(job), "queued": True}
    if not parsed_options["dry_run"]:
        job.status = "running"
        job.started_at = utcnow()
    await session.commit()
    result = await _process_rows(
        session,
        ctx,
        principal,
        entity_type,
        headers,
        rows,
        parsed_mapping,
        parsed_options,
    )
    stored = await session.get(ImportJob, job_id)
    if stored is None:
        raise NotFound(f"Задача импорта {job_id} не найдена", details={"import_id": job_id})
    stored.status = "completed"
    stored.processed_rows = result["processed_rows"]
    stored.created_rows = result["created_rows"]
    stored.updated_rows = result["updated_rows"]
    stored.skipped_rows = result["skipped_rows"]
    stored.errors = result["errors"]
    stored.finished_at = utcnow()
    await session.commit()
    return _report(
        stored,
        entity_type=entity_type,
        dry_run=parsed_options["dry_run"],
        total_rows=result["total_rows"],
        errors=result["errors"],
        created=result["created_rows"],
        updated=result["updated_rows"],
        skipped=result["skipped_rows"],
    )


async def get_import_job(session: AsyncSession, import_id: int) -> ImportJob:
    job = await session.get(ImportJob, import_id)
    if job is None:
        raise NotFound(f"Задача импорта {import_id} не найдена", details={"import_id": import_id})
    return job


async def import_status(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    import_id: int,
) -> dict[str, Any]:
    job = await get_import_job(session, import_id)
    return _serialize_job(job)


async def list_imports(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(ImportJob)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=ImportJob.id,
        secret="crm-imports",
        scope="crm.imports.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [_serialize_job(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def handle_import_job(ctx: AppContext, payload: dict[str, Any]) -> None:
    raw_id = payload.get("import_id")
    if not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise ValidationError("В payload импорта нет import_id", details={"payload": payload})
    async with ctx.session_factory() as session:
        job = await session.get(ImportJob, raw_id)
        if job is None:
            return
        if job.status == "completed":
            return
        set_session_tenant(session, job.tenant_id)
        job.status = "running"
        job.started_at = utcnow()
        await session.commit()
        entity_type = job.entity_type
        mapping = dict(job.mapping or {})
        options = dict(job.options or {})
        source_data = job.source_data or ""
        filename = job.filename
        tenant_id = job.tenant_id
    try:
        data = base64.b64decode(source_data)
        headers, rows = parse_import_file(data, filename)
        principal = Principal(
            actor_type="system",
            actor_id="import",
            is_superadmin=True,
            tenant_id=tenant_id,
        )
        async with ctx.session_factory() as session:
            set_session_tenant(session, tenant_id)
            result = await _process_rows(
                session,
                ctx,
                principal,
                entity_type,
                headers,
                rows,
                mapping,
                options,
            )
        async with ctx.session_factory() as session:
            set_session_tenant(session, tenant_id)
            job = await session.get(ImportJob, raw_id)
            if job is None:
                return
            job.status = "completed"
            job.total_rows = result["total_rows"]
            job.processed_rows = result["processed_rows"]
            job.created_rows = result["created_rows"]
            job.updated_rows = result["updated_rows"]
            job.skipped_rows = result["skipped_rows"]
            job.errors = result["errors"]
            job.source_data = None
            job.finished_at = utcnow()
            await session.commit()
    except Exception:
        async with ctx.session_factory() as session:
            set_session_tenant(session, tenant_id)
            job = await session.get(ImportJob, raw_id)
            if job is not None:
                job.status = "failed"
                job.finished_at = utcnow()
                await session.commit()
        raise


def export_columns(entity_type: str) -> list[str]:
    if entity_type == "contact":
        return [
            "id",
            "name",
            "first_name",
            "last_name",
            "email",
            "phone",
            "external_id",
            "position",
            "owner",
            "company_id",
            "tags",
            "custom_fields",
            "created_at",
            "updated_at",
        ]
    if entity_type == "company":
        return [
            "id",
            "name",
            "domain",
            "email",
            "phone",
            "external_id",
            "owner",
            "description",
            "tags",
            "custom_fields",
            "created_at",
            "updated_at",
        ]
    return [
        "id",
        "title",
        "description",
        "pipeline_id",
        "stage_id",
        "contact_id",
        "company_id",
        "amount_minor",
        "currency",
        "external_id",
        "owner",
        "status",
        "lost_reason",
        "tags",
        "custom_fields",
        "created_at",
        "updated_at",
        "closed_at",
    ]


async def collect_export_rows(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    filters: dict[str, Any],
) -> list[dict[str, Any]]:
    _validate_entity_type(entity_type)
    limit = ctx.settings.export_max_rows
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    while len(rows) < limit:
        page_size = min(200, limit - len(rows))
        if entity_type == "contact":
            page = await contacts_service.list_contacts(
                session,
                ctx,
                principal,
                q=filters.get("q"),
                company_id=filters.get("company_id"),
                owner=filters.get("owner"),
                tag=filters.get("tag"),
                cursor=cursor,
                limit=page_size,
            )
        elif entity_type == "company":
            page = await contacts_service.list_companies(
                session,
                ctx,
                principal,
                q=filters.get("q"),
                owner=filters.get("owner"),
                tag=filters.get("tag"),
                cursor=cursor,
                limit=page_size,
            )
        else:
            page = await deals_service.list_deals(
                session,
                ctx,
                principal,
                q=filters.get("q"),
                pipeline_id=filters.get("pipeline_id"),
                stage_id=filters.get("stage_id"),
                contact_id=filters.get("contact_id"),
                company_id=filters.get("company_id"),
                owner=filters.get("owner"),
                status=filters.get("status"),
                tag=filters.get("tag"),
                cursor=cursor,
                limit=page_size,
            )
        items = list(page["items"])
        rows.extend(items)
        cursor = page.get("next_cursor")
        if not cursor or not items:
            break
    return rows[:limit]


def sanitize_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if text[:1] in FORMULA_PREFIXES:
        return "'" + text
    return text


def _csv_cell(value: Any) -> str:
    sanitized = sanitize_cell(value)
    if isinstance(sanitized, bool):
        return "true" if sanitized else "false"
    if isinstance(sanitized, str):
        return sanitized
    return str(sanitized)


def build_csv_lines(rows: list[dict[str, Any]], columns: list[str]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(columns)
    yield buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)
    for row in rows:
        writer.writerow([_csv_cell(row.get(column)) for column in columns])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)


def build_xlsx_bytes(rows: list[dict[str, Any]], columns: list[str]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "export"
    sheet.append(columns)
    for row in rows:
        sheet.append([sanitize_cell(row.get(column)) for column in columns])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def export_filename(entity_type: str, extension: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{entity_type}-{stamp}.{extension}"


async def export_records(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    export_format: str,
    filters: dict[str, Any],
) -> dict[str, Any]:
    _validate_entity_type(entity_type)
    if export_format not in EXPORT_FORMATS:
        raise ValidationError(
            "Недопустимый формат экспорта",
            details={"format": export_format, "available": sorted(EXPORT_FORMATS)},
        )
    rows = await collect_export_rows(
        session,
        ctx,
        principal,
        entity_type=entity_type,
        filters=filters,
    )
    columns = export_columns(entity_type)
    if export_format == "csv":
        content = "".join(build_csv_lines(rows, columns)).encode("utf-8-sig")
        content_type = "text/csv; charset=utf-8"
    else:
        content = build_xlsx_bytes(rows, columns)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.export",
        target=f"crm_export:{entity_type}",
        details={"format": export_format, "rows": len(rows), "filters": filters},
    )
    await session.commit()
    return {
        "entity_type": entity_type,
        "format": export_format,
        "filename": export_filename(entity_type, export_format),
        "content_type": content_type,
        "rows": len(rows),
        "columns": columns,
        "content_base64": base64.b64encode(content).decode("ascii"),
    }
