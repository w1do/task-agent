from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, String, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import CrmError, IdempotencyConflict, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.services.idempotency import (
    IdempotencyRecord,
    build_idempotency_record,
    canonical_hash,
    resolve_existing,
)

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
DEFAULT_CURRENCY = "RUB"
TASK_PRIORITIES = frozenset({"low", "normal", "high"})
TASK_STATUSES = frozenset({"open", "done", "cancelled"})
ENTITY_TYPES = frozenset({"contact", "company", "deal", "task"})
ACTIVITY_KINDS = frozenset({"call", "email", "meeting", "note", "system", "comment", "task"})


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def parse_datetime(value: Any, field: str) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValidationError(
                "Некорректная дата",
                details={"field": field, "value": value},
            ) from exc
    else:
        raise ValidationError(
            "Ожидается дата в формате ISO 8601",
            details={"field": field, "type": type(value).__name__},
        )
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def bounded_limit(limit: int) -> int:
    if limit < 1:
        raise ValidationError("limit должен быть положительным", details={"limit": limit})
    return min(limit, MAX_LIMIT)


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _invalid_cursor(reason: str) -> ValidationError:
    return ValidationError("Невалидный курсор", details={"code": "invalid_cursor", "reason": reason})


def encode_id_cursor(secret: str, scope: str, last_id: int) -> str:
    payload = json.dumps({"s": scope, "k": last_id}, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    return f"{_b64encode(payload)}.{_b64encode(signature)}"


def decode_id_cursor(secret: str, token: str, scope: str) -> int:
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise _invalid_cursor("format")
    try:
        payload = _b64decode(parts[0])
        signature = _b64decode(parts[1])
    except (binascii.Error, ValueError) as exc:
        raise _invalid_cursor("encoding") from exc
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise _invalid_cursor("signature")
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid_cursor("payload") from exc
    if not isinstance(body, dict) or body.get("s") != scope:
        raise _invalid_cursor("scope")
    last_id = body.get("k")
    if not isinstance(last_id, int) or isinstance(last_id, bool):
        raise _invalid_cursor("keys")
    return last_id


async def paginate(
    session: AsyncSession,
    statement: Select[Any],
    *,
    id_column: Any,
    secret: str,
    scope: str,
    cursor: str | None,
    limit: int,
    descending: bool = True,
) -> tuple[list[Any], int, str | None]:
    bounded = bounded_limit(limit)
    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    filtered = statement
    if cursor:
        last_id = decode_id_cursor(secret, cursor, scope)
        filtered = filtered.where(id_column < last_id if descending else id_column > last_id)
    ordered = filtered.order_by(
        id_column.desc() if descending else id_column.asc(),
    ).limit(bounded + 1)
    rows = list((await session.scalars(ordered)).all())
    upcoming: str | None = None
    if len(rows) > bounded:
        rows = rows[:bounded]
        upcoming = encode_id_cursor(secret, scope, int(rows[-1].id))
    return rows, int(total), upcoming


async def run_idempotent(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    scope: str,
    idempotency_key: str | None,
    payload: Any,
    resource_type: str,
    operation: str,
    target: str,
    action: Callable[[], Awaitable[tuple[dict[str, Any], str | None]]],
) -> dict[str, Any]:
    request_hash = canonical_hash(payload)
    if idempotency_key is not None:
        existing = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == scope,
                IdempotencyRecord.idempotency_key == idempotency_key,
            ),
        )
        if existing is not None:
            try:
                return resolve_existing(
                    existing,
                    scope=scope,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                )
            except IdempotencyConflict as exc:
                await audit.record_failure(
                    ctx,
                    actor=principal.actor,
                    operation=operation,
                    target=target,
                    reason=exc.message,
                    details={"code": exc.code, "idempotency_key": idempotency_key, "scope": scope},
                )
                raise
    try:
        response, resource_id = await action()
        if idempotency_key is not None:
            session.add(
                build_idempotency_record(
                    scope=scope,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    response=response,
                ),
            )
        await session.commit()
    except CrmError as exc:
        await session.rollback()
        await audit.record_failure(
            ctx,
            actor=principal.actor,
            operation=operation,
            target=target,
            reason=exc.message,
            details={"code": exc.code, "details": exc.details},
        )
        raise
    except IntegrityError:
        await session.rollback()
        if idempotency_key is None:
            raise
        existing = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == scope,
                IdempotencyRecord.idempotency_key == idempotency_key,
            ),
        )
        if existing is None:
            raise
        return resolve_existing(
            existing,
            scope=scope,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
    return response


def module_enabled(ctx: AppContext, name: str) -> bool:
    return any(module.name == name for module in ctx.app_modules)


def current_actor(principal: Principal | None) -> audit.Actor:
    if principal is None:
        return audit.Actor(actor_type="system", actor_id=None)
    return principal.actor


def ensure_positive_int(value: Any, field: str, *, minimum: int = 0) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            f"Поле «{field}» должно быть целым числом",
            details={"field": field},
        )
    if value < minimum:
        raise ValidationError(
            f"Поле «{field}» не может быть меньше {minimum}",
            details={"field": field, "minimum": minimum},
        )
    return value


def clean_tags(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("Теги должны быть списком строк", details={"field": "tags"})
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValidationError("Теги должны быть списком строк", details={"field": "tags"})
        cleaned = item.strip()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def clean_mapping(value: Any, field: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError(
            f"Поле «{field}» должно быть объектом",
            details={"field": field},
        )
    return dict(value)


def now_utc() -> datetime:
    return utcnow()


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def tag_condition(column: Any, tag: str) -> Any:
    escaped = escape_like(tag)
    return cast(column, String).like(f'%"{escaped}"%', escape="\\")


def lower_column(session: AsyncSession, column: Any) -> Any:
    if session.get_bind().dialect.name == "postgresql":
        return func.lower(column)
    return func.crm_lower(column)
