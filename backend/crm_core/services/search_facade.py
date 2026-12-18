from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import ForbiddenScope, ValidationError
from ..models import Collection, Record
from ..security import Principal
from . import access
from . import collections as collections_service
from . import records as records_service

SEARCH_LIMIT_MAX = 200


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _invalid_cursor(reason: str) -> ValidationError:
    return ValidationError(
        "Невалидный курсор",
        details={"code": "invalid_cursor", "reason": reason},
    )


def _collections_signature(slugs: list[str] | None) -> str:
    if not slugs:
        return "*"
    return ",".join(sorted(set(slugs)))


def encode_cursor(secret: str, *, last_id: int, query: str, signature: str) -> str:
    body = {"v": 1, "l": last_id, "q": query, "c": signature}
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    return f"{_b64encode(payload)}.{_b64encode(digest)}"


def decode_cursor(
    secret: str,
    token: str,
    *,
    query: str,
    signature: str,
) -> int:
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise _invalid_cursor("format")
    try:
        payload = _b64decode(parts[0])
        digest = _b64decode(parts[1])
    except (binascii.Error, ValueError) as exc:
        raise _invalid_cursor("encoding") from exc
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(digest, expected):
        raise _invalid_cursor("signature")
    try:
        body = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid_cursor("payload") from exc
    if not isinstance(body, dict) or body.get("v") != 1:
        raise _invalid_cursor("version")
    if body.get("q") != query or body.get("c") != signature:
        raise _invalid_cursor("request")
    last_id = body.get("l")
    if not isinstance(last_id, int) or isinstance(last_id, bool) or last_id < 0:
        raise _invalid_cursor("keys")
    return last_id


def _parse_collection_slugs(raw: list[str] | None) -> list[str]:
    slugs: list[str] = []
    for item in raw or []:
        for part in str(item).split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in slugs:
                slugs.append(cleaned)
    return slugs


async def _select_collections(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    slugs: list[str],
) -> list[Collection]:
    if principal.scopes is not None and not any(
        scope.startswith(("records:read:", "records:write:"))
        for scope in principal.scopes
    ):
        await _record_scope_failure(ctx, principal, "records:read:*")
        raise ForbiddenScope(
            "Недостаточно прав ключа агента",
            details={"required_scope": "records:read:*", "scopes": sorted(principal.scopes)},
        )
    if not slugs:
        return await collections_service.list_collections(session, principal)
    selected: list[Collection] = []
    for slug in slugs:
        collection = await collections_service.get_by_slug(session, slug)
        if principal.scopes is not None:
            required = f"records:read:{slug}"
            if not (
                principal.has_scope(required)
                or principal.has_scope(f"records:write:{slug}")
            ):
                await _record_scope_failure(ctx, principal, required)
                raise ForbiddenScope(
                    "Недостаточно прав ключа агента",
                    details={"required_scope": required, "scopes": sorted(principal.scopes)},
                )
        elif not await access.can_read(session, principal, collection):
            continue
        selected.append(collection)
    return selected


async def _record_scope_failure(
    ctx: AppContext,
    principal: Principal,
    required_scope: str,
) -> None:
    from . import audit

    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation="auth.scope",
        target="/api/search",
        reason="Недостаточно прав ключа агента",
        details={"code": "FORBIDDEN_SCOPE", "required_scope": required_scope},
    )


async def search_records(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    query: str,
    collections: list[str] | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    if not query.strip():
        raise ValidationError("Укажите строку поиска", details={"q": query})
    bounded_limit = min(max(limit, 1), SEARCH_LIMIT_MAX)
    slugs = _parse_collection_slugs(collections)
    selected = await _select_collections(session, ctx, principal, slugs)
    signature = _collections_signature(slugs)
    last_id: int | None = None
    if cursor is not None:
        secret = ctx.settings.secret_key.get_secret_value()
        last_id = decode_cursor(secret, cursor, query=query, signature=signature)
    empty = {
        "query": query,
        "total": 0,
        "limit": bounded_limit,
        "items": [],
        "collections": [],
        "next_cursor": None,
    }
    if not selected:
        return empty
    collection_conditions: list[Any] = []
    eligible: dict[int, Collection] = {}
    for collection in selected:
        groups = await access.row_rule_groups(session, principal, collection, write=False)
        if groups is not None and not groups:
            continue
        fields_by_key = {field.key: field for field in collection.fields}
        condition: Any = Record.collection_id == collection.id
        if groups is not None:
            condition = and_(
                condition,
                records_service._row_groups_condition(
                    session,
                    ctx.registry,
                    fields_by_key,
                    groups,
                    principal,
                ),
            )
        collection_conditions.append(condition)
        eligible[int(collection.id)] = collection
    if not collection_conditions:
        return empty
    search_condition = records_service._search_condition(
        session,
        query,
        ctx.settings.search_config,
    )
    base_conditions: list[Any] = [
        Record.deleted_at.is_(None),
        or_(*collection_conditions),
        search_condition,
    ]
    total = int(
        await session.scalar(select(func.count()).select_from(Record).where(*base_conditions)) or 0,
    )
    statement = select(Record).where(*base_conditions)
    if last_id is not None:
        statement = statement.where(Record.id > last_id)
    fetched = list(
        (await session.scalars(statement.order_by(Record.id.asc()).limit(bounded_limit + 1))).all(),
    )
    has_more = len(fetched) > bounded_limit
    page = fetched[:bounded_limit]
    next_cursor: str | None = None
    if has_more and page:
        secret = ctx.settings.secret_key.get_secret_value()
        next_cursor = encode_cursor(
            secret,
            last_id=page[-1].id,
            query=query,
            signature=signature,
        )
    grouped: dict[int, list[Record]] = {}
    for record in page:
        grouped.setdefault(record.collection_id, []).append(record)
    grouped_payload: list[dict[str, Any]] = []
    flat_items: list[dict[str, Any]] = []
    for collection_id, rows in grouped.items():
        group_collection = eligible.get(collection_id)
        if group_collection is None:
            continue
        serialized = await records_service.serialize_records(
            session,
            ctx,
            group_collection,
            rows,
            principal=principal,
        )
        flat_items.extend(serialized)
        grouped_payload.append(
            {
                "slug": group_collection.slug,
                "total": len(serialized),
                "items": serialized,
            },
        )
    return {
        "query": query,
        "total": total,
        "limit": bounded_limit,
        "items": flat_items,
        "collections": grouped_payload,
        "next_cursor": next_cursor,
    }
