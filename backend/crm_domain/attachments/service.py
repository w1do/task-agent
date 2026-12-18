from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import (
    AttachmentContentMismatch,
    AttachmentTypeNotAllowed,
    CrmError,
    ForbiddenScope,
    InvalidAttachmentLink,
    NotFound,
    ValidationError,
)
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_domain import events
from crm_domain.attachments.models import Attachment
from crm_domain.attachments.storage import LocalFileStorage, build_storage
from crm_domain.common import ENTITY_TYPES, iso, paginate

ALLOWED_TYPES: dict[str, frozenset[str]] = {
    "application/pdf": frozenset({"pdf"}),
    "image/png": frozenset({"png"}),
    "image/jpeg": frozenset({"jpg", "jpeg"}),
    "image/gif": frozenset({"gif"}),
    "image/webp": frozenset({"webp"}),
    "text/plain": frozenset({"txt"}),
    "text/csv": frozenset({"csv"}),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": frozenset({"xlsx"}),
}
EXTENSION_TYPES: dict[str, str] = {
    extension: content_type
    for content_type, extensions in ALLOWED_TYPES.items()
    for extension in extensions
}
ENTITY_FAMILIES = {
    "contact": "contacts",
    "company": "companies",
    "deal": "deals",
    "task": "tasks",
}
FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._ ()-]+")


def storage_for(ctx: AppContext) -> LocalFileStorage:
    return build_storage(Path(ctx.settings.resolved_attachments_dir))


def sanitize_filename(raw: str | None) -> str:
    value = (raw or "file").replace("\\", "/").split("/")[-1].strip()
    cleaned = FILENAME_PATTERN.sub("_", value)
    cleaned = cleaned.strip(".")
    if not cleaned:
        cleaned = "file"
    return cleaned[:300]


def _extension(filename: str) -> str:
    _, _, tail = filename.rpartition(".")
    return tail.lower() if tail and tail != filename else ""


def resolve_content_type(filename: str, declared: str | None) -> tuple[str, str]:
    extension = _extension(filename)
    declared_type = (declared or "").split(";", 1)[0].strip().lower()
    if not declared_type:
        declared_type = EXTENSION_TYPES.get(extension, "")
    if declared_type not in ALLOWED_TYPES:
        raise AttachmentTypeNotAllowed(
            "Тип вложения не разрешён",
            details={
                "content_type": declared_type or None,
                "allowed": sorted(ALLOWED_TYPES),
            },
        )
    if extension not in ALLOWED_TYPES[declared_type]:
        raise AttachmentTypeNotAllowed(
            "Расширение файла не соответствует разрешённому типу",
            details={
                "content_type": declared_type,
                "extension": extension,
                "allowed_extensions": sorted(ALLOWED_TYPES[declared_type]),
            },
        )
    return declared_type, extension


def _is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            data.decode("cp1251")
        except UnicodeDecodeError:
            return False
    return True


def content_matches(content_type: str, data: bytes) -> bool:
    if content_type == "application/pdf":
        return data.startswith(b"%PDF")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if content_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        return data.startswith(b"PK\x03\x04")
    if content_type in {"text/plain", "text/csv"}:
        return _is_text(data)
    return False


async def _load_entity(
    session: AsyncSession,
    entity_type: str,
    entity_id: int,
) -> Any:
    if entity_type not in ENTITY_TYPES or entity_type not in ENTITY_FAMILIES:
        raise ValidationError(
            "Неизвестный тип сущности вложения",
            details={"entity_type": entity_type, "available": sorted(ENTITY_FAMILIES)},
        )
    if not isinstance(entity_id, int) or isinstance(entity_id, bool):
        raise ValidationError(
            "Идентификатор сущности должен быть целым числом",
            details={"field": "entity_id"},
        )
    model: Any
    if entity_type == "contact":
        from crm_domain.contacts.models import Contact

        model = Contact
    elif entity_type == "company":
        from crm_domain.contacts.models import Company

        model = Company
    elif entity_type == "deal":
        from crm_domain.deals.models import Deal

        model = Deal
    else:
        from crm_domain.tasks.models import Task

        model = Task
    entity: Any = await session.get(model, entity_id)
    if entity is None or getattr(entity, "deleted_at", None) is not None:
        raise NotFound(
            f"Сущность {entity_type} {entity_id} не найдена",
            details={"entity_type": entity_type, "entity_id": entity_id},
        )
    return entity


def require_entity_scope(principal: Principal, entity_type: str, *, write: bool) -> None:
    if principal.scopes is None:
        return
    family = ENTITY_FAMILIES.get(entity_type)
    if family is None:
        raise ValidationError(
            "Неизвестный тип сущности вложения",
            details={"entity_type": entity_type},
        )
    required = f"crm:{family}:{'write' if write else 'read'}"
    if not principal.has_scope(required):
        raise ForbiddenScope(
            "Недостаточно прав ключа агента",
            details={"required_scope": required, "scopes": sorted(principal.scopes)},
        )


def serialize_attachment(attachment: Attachment) -> dict[str, Any]:
    return {
        "id": attachment.id,
        "entity_type": attachment.entity_type,
        "entity_id": attachment.entity_id,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "checksum_sha256": attachment.checksum_sha256,
        "uploaded_by": attachment.uploaded_by,
        "created_at": iso(attachment.created_at),
    }


async def upload_attachment(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    entity_id: int,
    filename: str | None,
    content_type: str | None,
    data: bytes,
) -> dict[str, Any]:
    await _load_entity(session, entity_type, entity_id)
    require_entity_scope(principal, entity_type, write=True)
    if len(data) > ctx.settings.attachment_max_bytes:
        raise CrmError(
            "Размер вложения превышает лимит",
            code="PAYLOAD_TOO_LARGE",
            details={
                "size_bytes": len(data),
                "max_bytes": ctx.settings.attachment_max_bytes,
            },
        )
    safe_name = sanitize_filename(filename)
    resolved_type, extension = resolve_content_type(safe_name, content_type)
    if not content_matches(resolved_type, data):
        raise AttachmentContentMismatch(
            "Содержимое вложения не соответствует заявленному типу",
            details={"content_type": resolved_type, "filename": safe_name},
        )
    storage = storage_for(ctx)
    storage_key = f"{uuid4().hex}.{extension}"
    storage.save(storage_key, data)
    attachment = Attachment(
        tenant_id=principal.tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=safe_name,
        storage_key=storage_key,
        content_type=resolved_type,
        size_bytes=len(data),
        checksum_sha256=hashlib.sha256(data).hexdigest(),
        uploaded_by=principal.actor_id,
    )
    session.add(attachment)
    await session.flush()
    response = serialize_attachment(attachment)
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.attachment.create",
        target=f"crm_attachment:{attachment.id}",
        details={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "filename": safe_name,
            "content_type": resolved_type,
            "size_bytes": len(data),
        },
    )
    await events.emit(
        session,
        ctx,
        principal,
        "attachment.uploaded",
        {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "title": "Вложение добавлено",
            "data": {"attachment_id": attachment.id, "filename": safe_name},
        },
    )
    await session.commit()
    return response


async def list_attachments(
    session: AsyncSession,
    _ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    entity_id: int,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    await _load_entity(session, entity_type, entity_id)
    require_entity_scope(principal, entity_type, write=False)
    statement = select(Attachment).where(
        Attachment.entity_type == entity_type,
        Attachment.entity_id == entity_id,
    )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Attachment.id,
        secret="crm-attachments",
        scope=f"crm.attachments:{entity_type}:{entity_id}",
        cursor=cursor,
        limit=limit,
    )
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "items": [serialize_attachment(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def get_attachment(session: AsyncSession, attachment_id: int) -> Attachment:
    attachment = await session.get(Attachment, attachment_id)
    if attachment is None:
        raise NotFound(
            f"Вложение {attachment_id} не найдено",
            details={"attachment_id": attachment_id},
        )
    return attachment


async def delete_attachment(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    attachment_id: int,
) -> dict[str, Any]:
    attachment = await get_attachment(session, attachment_id)
    require_entity_scope(principal, attachment.entity_type, write=True)
    storage = storage_for(ctx)
    storage.delete(attachment.storage_key)
    entity_type = attachment.entity_type
    entity_id = attachment.entity_id
    filename = attachment.filename
    await session.delete(attachment)
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.attachment.delete",
        target=f"crm_attachment:{attachment_id}",
        details={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "filename": filename,
        },
    )
    await events.emit(
        session,
        ctx,
        principal,
        "attachment.deleted",
        {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "title": "Вложение удалено",
            "data": {"attachment_id": attachment_id, "filename": filename},
        },
    )
    await session.commit()
    return {"deleted": True, "id": attachment_id}


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _signing_key(ctx: AppContext) -> bytes:
    secret = ctx.settings.secret_key.get_secret_value()
    return hashlib.sha256(f"{secret}:attachment-link".encode()).digest()


def create_download_token(ctx: AppContext, attachment: Attachment) -> tuple[str, datetime]:
    expires_at = utcnow() + timedelta(seconds=ctx.settings.attachment_link_ttl_seconds)
    payload = json.dumps(
        {
            "a": attachment.id,
            "t": attachment.tenant_id,
            "e": int(expires_at.replace(tzinfo=UTC).timestamp()),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    signature = hmac.new(_signing_key(ctx), payload, hashlib.sha256).digest()
    return f"{_b64encode(payload)}.{_b64encode(signature)}", expires_at


def verify_download_token(ctx: AppContext, attachment_id: int, token: str) -> None:
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        )
    try:
        payload = _b64decode(parts[0])
        signature = _b64decode(parts[1])
    except (binascii.Error, ValueError) as exc:
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        ) from exc
    expected = hmac.new(_signing_key(ctx), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        )
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        ) from exc
    if not isinstance(body, dict) or body.get("a") != attachment_id:
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        )
    expires = body.get("e")
    if not isinstance(expires, int) or expires < int(datetime.now(UTC).timestamp()):
        raise InvalidAttachmentLink(
            "Ссылка на скачивание вложения недействительна или истекла",
            details={"attachment_id": attachment_id},
        )


async def create_download_link(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    attachment_id: int,
) -> dict[str, Any]:
    attachment = await get_attachment(session, attachment_id)
    require_entity_scope(principal, attachment.entity_type, write=False)
    token, expires_at = create_download_token(ctx, attachment)
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.attachment.download_link",
        target=f"crm_attachment:{attachment.id}",
        details={"expires_at": iso(expires_at)},
    )
    await session.commit()
    return {
        "attachment_id": attachment.id,
        "token": token,
        "expires_at": iso(expires_at),
        "path": f"/api/crm/attachments/{attachment.id}/download?token={token}",
    }


async def read_attachment_content(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    attachment_id: int,
    *,
    token: str | None,
) -> tuple[Attachment, bytes]:
    attachment = await get_attachment(session, attachment_id)
    if token is not None:
        verify_download_token(ctx, attachment.id, token)
    require_entity_scope(principal, attachment.entity_type, write=False)
    storage = storage_for(ctx)
    try:
        content = storage.read(attachment.storage_key)
    except FileNotFoundError as exc:
        raise NotFound(
            f"Файл вложения {attachment_id} отсутствует в хранилище",
            details={"attachment_id": attachment_id},
        ) from exc
    return attachment, content
