from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NameConflict, NotFound, ValidationError
from ..models import Role


def _validate_permissions(permissions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for item in permissions:
        collection = item.get("collection")
        if not isinstance(collection, str) or not collection.strip():
            raise ValidationError(
                "У права в роли должен быть collection",
                details={"permission": item},
            )
        raw = dict(item)
        raw["collection"] = collection.strip()
        for key in ("field_read_allow", "field_write_allow"):
            value = raw.get(key)
            if value is not None and not isinstance(value, list):
                raise ValidationError(
                    f"Поле {key} должно быть списком",
                    details={"permission": item},
                )
        for key in ("field_read_deny", "field_write_deny", "row_rules"):
            value = raw.get(key)
            if value is not None and not isinstance(value, list):
                raise ValidationError(
                    f"Поле {key} должно быть списком",
                    details={"permission": item},
                )
            raw[key] = value or []
        cleaned.append(raw)
    return cleaned


def serialize_role(role: Role) -> dict[str, Any]:
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "permissions": role.permissions or [],
        "created_at": role.created_at.isoformat() if role.created_at else None,
        "updated_at": role.updated_at.isoformat() if role.updated_at else None,
    }


async def list_roles(session: AsyncSession) -> list[Role]:
    return list((await session.scalars(select(Role).order_by(Role.id))).all())


async def get_role(session: AsyncSession, role_id: int) -> Role:
    role = await session.get(Role, role_id)
    if role is None:
        raise NotFound(f"Роль {role_id} не найдена", details={"role_id": role_id})
    return role


async def create_role(
    session: AsyncSession,
    *,
    name: str,
    description: str | None,
    permissions: list[dict[str, Any]],
) -> Role:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValidationError("Укажите название роли", details={"name": name})
    if await session.scalar(select(Role).where(Role.name == cleaned_name)) is not None:
        raise NameConflict(f"Роль «{cleaned_name}» уже существует", details={"name": cleaned_name})
    role = Role(
        name=cleaned_name,
        description=description,
        permissions=_validate_permissions(permissions),
    )
    session.add(role)
    await session.flush()
    return role


async def update_role(
    session: AsyncSession,
    role: Role,
    *,
    name: str,
    description: str | None,
    permissions: list[dict[str, Any]],
) -> Role:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValidationError("Укажите название роли", details={"name": name})
    duplicate = await session.scalar(
        select(Role).where(Role.name == cleaned_name, Role.id != role.id),
    )
    if duplicate is not None:
        raise NameConflict(f"Роль «{cleaned_name}» уже существует", details={"name": cleaned_name})
    role.name = cleaned_name
    role.description = description
    role.permissions = _validate_permissions(permissions)
    await session.flush()
    return role


async def delete_role(session: AsyncSession, role: Role) -> None:
    await session.delete(role)
    await session.flush()
