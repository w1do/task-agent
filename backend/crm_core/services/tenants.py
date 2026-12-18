from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NameConflict, NotFound, ValidationError
from ..models import Tenant
from ..tenancy import DEFAULT_TENANT_ID, DEFAULT_TENANT_NAME, DEFAULT_TENANT_SLUG

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


def normalize_slug(slug: str) -> str:
    normalized = (slug or "").strip().lower()
    if not SLUG_PATTERN.match(normalized):
        raise ValidationError(
            "Некорректный слаг тенанта",
            details={"slug": slug, "pattern": SLUG_PATTERN.pattern},
        )
    return normalized


def serialize_tenant(tenant: Tenant) -> dict[str, Any]:
    return {
        "id": tenant.id,
        "slug": tenant.slug,
        "name": tenant.name,
        "created_at": tenant.created_at.isoformat() if tenant.created_at else None,
    }


async def ensure_default_tenant(session: AsyncSession) -> Tenant:
    tenant = await session.get(Tenant, DEFAULT_TENANT_ID)
    if tenant is not None:
        return tenant
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == DEFAULT_TENANT_SLUG))
    if tenant is not None:
        return tenant
    tenant = Tenant(
        id=DEFAULT_TENANT_ID,
        slug=DEFAULT_TENANT_SLUG,
        name=DEFAULT_TENANT_NAME,
    )
    session.add(tenant)
    await session.flush()
    return tenant


async def create_tenant(session: AsyncSession, *, slug: str, name: str) -> Tenant:
    normalized = normalize_slug(slug)
    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValidationError("Укажите название тенанта", details={"name": name})
    existing = await session.scalar(select(Tenant).where(Tenant.slug == normalized))
    if existing is not None:
        raise NameConflict(
            f"Тенант со слагом {normalized} уже существует",
            details={"slug": normalized},
        )
    tenant = Tenant(slug=normalized, name=cleaned_name)
    session.add(tenant)
    await session.flush()
    return tenant


async def list_tenants(session: AsyncSession) -> list[Tenant]:
    return list((await session.scalars(select(Tenant).order_by(Tenant.id))).all())


async def get_by_slug(session: AsyncSession, slug: str) -> Tenant:
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise NotFound(f"Тенант «{slug}» не найден", details={"tenant": slug})
    return tenant


async def get_by_id(session: AsyncSession, tenant_id: int) -> Tenant:
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound(f"Тенант {tenant_id} не найден", details={"tenant_id": tenant_id})
    return tenant
