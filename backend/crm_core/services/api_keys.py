from __future__ import annotations

import hmac
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..errors import NameConflict, NotFound, ValidationError
from ..models import ApiKey, utcnow
from ..security import generate_api_key, hash_secret

SCOPE_PATTERN = re.compile(r"^records:(read|write|delete):(\*|[a-z0-9_]+)$")
CRM_SCOPE_PATTERN = re.compile(
    r"^crm:(contacts|companies|deals|pipelines|tasks|timeline|jobs|attachments|imports|dedup|"
    r"webhooks|automations|reports):(read|write)$",
)
STATIC_SCOPES = frozenset(
    {
        "schema:read",
        "schema:draft",
        "schema:apply",
        "audit:read",
        "views:read",
        "views:write",
        "admin:*",
    },
)
LEGACY_SCOPES = (
    "records:read:*",
    "records:write:*",
    "records:delete:*",
    "schema:read",
    "schema:draft",
    "schema:apply",
    "audit:read",
    "views:read",
    "views:write",
    "admin:*",
    "crm:contacts:read",
    "crm:contacts:write",
    "crm:companies:read",
    "crm:companies:write",
    "crm:deals:read",
    "crm:deals:write",
    "crm:pipelines:read",
    "crm:pipelines:write",
    "crm:tasks:read",
    "crm:tasks:write",
    "crm:timeline:read",
    "crm:timeline:write",
    "crm:jobs:read",
    "crm:jobs:write",
    "crm:attachments:read",
    "crm:attachments:write",
    "crm:imports:read",
    "crm:imports:write",
    "crm:dedup:read",
    "crm:dedup:write",
    "crm:webhooks:read",
    "crm:webhooks:write",
    "crm:automations:read",
    "crm:automations:write",
    "crm:reports:read",
)


def validate_scopes(scopes: list[str]) -> list[str]:
    cleaned = sorted({item.strip() for item in scopes if item.strip()})
    if not cleaned:
        raise ValidationError("Укажите хотя бы один scope ключа", details={"scopes": scopes})
    invalid = [
        scope
        for scope in cleaned
        if scope not in STATIC_SCOPES
        and not SCOPE_PATTERN.match(scope)
        and not CRM_SCOPE_PATTERN.match(scope)
    ]
    if invalid:
        raise ValidationError(
            "Недопустимые scopes ключа",
            details={"invalid": invalid, "available": sorted(STATIC_SCOPES)},
        )
    return cleaned


def serialize_key(key: ApiKey) -> dict[str, Any]:
    return {
        "id": key.id,
        "name": key.name,
        "prefix": key.prefix,
        "scopes": list(key.scopes or []),
        "legacy": key.legacy,
        "expires_at": key.expires_at.isoformat() if key.expires_at else None,
        "revoked_at": key.revoked_at.isoformat() if key.revoked_at else None,
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
        "created_by": key.created_by,
        "created_at": key.created_at.isoformat() if key.created_at else None,
    }


async def create_key(
    session: AsyncSession,
    *,
    name: str,
    scopes: list[str],
    created_by: str | None,
    expires_at: datetime | None = None,
    legacy: bool = False,
    prefix: str | None = None,
    raw_key: str | None = None,
) -> tuple[ApiKey, str]:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValidationError("Укажите название ключа", details={"name": name})
    normalized_scopes = validate_scopes(scopes)
    if raw_key is not None:
        key_hash = hash_secret(raw_key)
        key_prefix = prefix or f"crm_{key_hash[:12]}"
    else:
        raw_key, key_prefix, key_hash = generate_api_key()
    duplicate = await session.scalar(
        select(ApiKey).where(
            (ApiKey.prefix == key_prefix) | (ApiKey.key_hash == key_hash),
        ),
    )
    if duplicate is not None:
        raise NameConflict("Ключ с таким префиксом уже существует", details={"prefix": key_prefix})
    key = ApiKey(
        name=cleaned_name,
        prefix=key_prefix,
        key_hash=key_hash,
        scopes=normalized_scopes,
        legacy=legacy,
        expires_at=expires_at,
        created_by=created_by,
    )
    session.add(key)
    await session.flush()
    return key, raw_key


async def list_keys(session: AsyncSession) -> list[ApiKey]:
    return list((await session.scalars(select(ApiKey).order_by(ApiKey.id))).all())


async def get_key(session: AsyncSession, key_id: int) -> ApiKey:
    key = await session.get(ApiKey, key_id)
    if key is None:
        raise NotFound(f"Ключ {key_id} не найден", details={"key_id": key_id})
    return key


async def revoke_key(session: AsyncSession, key_id: int) -> ApiKey:
    key = await get_key(session, key_id)
    if key.revoked_at is None:
        key.revoked_at = utcnow()
    await session.flush()
    return key


async def find_by_raw(session: AsyncSession, raw_key: str) -> ApiKey | None:
    candidate = hash_secret(raw_key)
    key = await session.scalar(select(ApiKey).where(ApiKey.key_hash == candidate))
    if key is None:
        return None
    if not hmac.compare_digest(key.key_hash, candidate):
        return None
    return key


async def ensure_legacy_key(session: AsyncSession, settings: Settings) -> ApiKey:
    raw_key = settings.mcp_api_key.get_secret_value()
    candidate = hash_secret(raw_key)
    existing = await session.scalar(select(ApiKey).where(ApiKey.key_hash == candidate))
    if existing is not None:
        if not existing.legacy:
            existing.legacy = True
        await session.commit()
        return existing
    key, _ = await create_key(
        session,
        name="legacy CRM_MCP_API_KEY",
        scopes=list(LEGACY_SCOPES),
        created_by="system:env",
        legacy=True,
        prefix=f"legacy_{candidate[:12]}",
        raw_key=raw_key,
    )
    await session.commit()
    await session.refresh(key)
    return key
