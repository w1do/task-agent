from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import Forbidden, ForbiddenScope
from ..models import Collection, CollectionPermission, Record, Role, UserRole
from ..security import Principal
from . import audit

ROW_OPERATORS = frozenset({"eq", "ne", "contains", "gt", "gte", "lt", "lte"})
OWNER_FIELDS = frozenset({"owner", "created_by"})
SELF_VALUES = frozenset({"current_user", "current user", "me"})
RULE_PATTERN = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(==|!=|>=|<=|=|>|<|eq|ne|contains|gt|gte|lt|lte)\s*(.+?)\s*$",
)
OPERATOR_ALIASES = {
    "==": "eq",
    "=": "eq",
    "!=": "ne",
    ">": "gt",
    ">=": "gte",
    "<": "lt",
    "<=": "lte",
}


@dataclass(frozen=True)
class RowRule:
    field: str
    op: str
    value: str


@dataclass(frozen=True)
class PermissionGrant:
    can_read: bool
    can_write: bool
    field_read_allow: tuple[str, ...] | None
    field_read_deny: frozenset[str]
    field_write_allow: tuple[str, ...] | None
    field_write_deny: frozenset[str]
    row_rules: tuple[RowRule, ...]


def _string_list(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str))


def _deny_set(value: Any) -> frozenset[str]:
    if not isinstance(value, list):
        return frozenset()
    return frozenset(str(item) for item in value if isinstance(item, str))


def _parse_rules(raw: Any) -> tuple[RowRule, ...]:
    if not isinstance(raw, list):
        return ()
    rules: list[RowRule] = []
    for item in raw:
        field: Any = None
        op: Any = "eq"
        value: Any = None
        if isinstance(item, str):
            match = RULE_PATTERN.match(item)
            if match is None:
                continue
            field, op, value = match.group(1), match.group(2), match.group(3)
        elif isinstance(item, dict):
            field = item.get("field")
            op = item.get("op", item.get("operator", "eq"))
            value = item.get("value")
        else:
            continue
        if not isinstance(field, str) or not field.strip():
            continue
        op_text = OPERATOR_ALIASES.get(str(op).strip().lower(), str(op).strip().lower())
        if op_text not in ROW_OPERATORS:
            continue
        if value is None:
            value_text = ""
        else:
            value_text = str(value)
        field_text = field.strip()
        if field_text.lower() in OWNER_FIELDS:
            field_text = field_text.lower()
        rules.append(RowRule(field=field_text, op=op_text, value=value_text))
    return tuple(rules)


def _grant_from_mapping(mapping: dict[str, Any]) -> PermissionGrant | None:
    can_read = bool(mapping.get("can_read", False))
    can_write = bool(mapping.get("can_write", False))
    if can_write and not can_read:
        can_read = True
    if not can_read and not can_write:
        return None
    return PermissionGrant(
        can_read=can_read,
        can_write=can_write,
        field_read_allow=_string_list(mapping.get("field_read_allow")),
        field_read_deny=_deny_set(mapping.get("field_read_deny")),
        field_write_allow=_string_list(mapping.get("field_write_allow")),
        field_write_deny=_deny_set(mapping.get("field_write_deny")),
        row_rules=_parse_rules(mapping.get("row_rules")),
    )


def _grant_from_row(row: CollectionPermission) -> PermissionGrant | None:
    return _grant_from_mapping(
        {
            "can_read": row.can_read,
            "can_write": row.can_write,
            "field_read_allow": row.field_read_allow,
            "field_read_deny": row.field_read_deny,
            "field_write_allow": row.field_write_allow,
            "field_write_deny": row.field_write_deny,
            "row_rules": row.row_rules,
        },
    )


async def _grants(
    session: AsyncSession,
    principal: Principal,
    collection: Collection,
) -> list[PermissionGrant] | None:
    if principal.is_superadmin or principal.scopes is not None:
        return None
    if principal.user_id is None:
        return []
    grants: list[PermissionGrant] = []
    direct = await session.scalar(
        select(CollectionPermission).where(
            CollectionPermission.user_id == principal.user_id,
            CollectionPermission.collection_id == collection.id,
        ),
    )
    if direct is not None:
        grant = _grant_from_row(direct)
        if grant is not None:
            grants.append(grant)
    roles = list(
        (await session.scalars(
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == principal.user_id),
        )).all(),
    )
    for role in roles:
        for item in role.permissions or []:
            if not isinstance(item, dict):
                continue
            slug = str(item.get("collection") or "")
            if slug not in {collection.slug, "*"}:
                continue
            grant = _grant_from_mapping(item)
            if grant is not None:
                grants.append(grant)
    return grants


async def can_read(session: AsyncSession, principal: Principal, collection: Collection) -> bool:
    if principal.is_superadmin:
        return True
    if principal.scopes is not None:
        return principal.has_scope(f"records:read:{collection.slug}") or principal.has_scope(
            f"records:write:{collection.slug}",
        )
    grants = await _grants(session, principal, collection)
    return any(grant.can_read for grant in grants or [])


async def can_write(session: AsyncSession, principal: Principal, collection: Collection) -> bool:
    if principal.is_superadmin:
        return True
    if principal.scopes is not None:
        return principal.has_scope(f"records:write:{collection.slug}")
    grants = await _grants(session, principal, collection)
    return any(grant.can_write for grant in grants or [])


async def can_manage(session: AsyncSession, principal: Principal, collection: Collection) -> bool:
    if principal.is_superadmin:
        return True
    if principal.scopes is not None:
        return principal.has_scope(f"records:delete:{collection.slug}")
    return await can_write(session, principal, collection)


async def _access_grants(
    session: AsyncSession,
    principal: Principal,
    collection: Collection,
    *,
    write: bool,
) -> list[PermissionGrant] | None:
    grants = await _grants(session, principal, collection)
    if grants is None:
        return None
    return [grant for grant in grants if (grant.can_write if write else grant.can_read)]


async def allowed_fields(
    session: AsyncSession,
    principal: Principal | None,
    collection: Collection,
    *,
    write: bool = False,
) -> set[str] | None:
    if principal is None:
        return None
    all_keys = {field.key for field in collection.fields}
    if principal.is_superadmin or principal.scopes is not None:
        return None
    grants = await _access_grants(session, principal, collection, write=write)
    if grants is None:
        return None
    if not grants:
        return set()
    allowed: set[str] = set()
    for grant in grants:
        allow = grant.field_write_allow if write else grant.field_read_allow
        deny = grant.field_write_deny if write else grant.field_read_deny
        base = all_keys if allow is None else (all_keys & set(allow))
        allowed |= base - set(deny)
    return allowed


async def row_rule_groups(
    session: AsyncSession,
    principal: Principal | None,
    collection: Collection,
    *,
    write: bool = False,
) -> list[list[RowRule]] | None:
    if principal is None:
        return None
    if principal.is_superadmin or principal.scopes is not None:
        return None
    grants = await _access_grants(session, principal, collection, write=write)
    if grants is None:
        return None
    if not grants:
        return []
    groups: list[list[RowRule]] = []
    for grant in grants:
        if not grant.row_rules:
            return None
        groups.append(list(grant.row_rules))
    return groups


def substitute_rule_value(value: str, principal: Principal | None) -> str:
    if principal is None:
        return value
    replacements = {
        "{{user.id}}": str(principal.user_id or ""),
        "{{user.email}}": principal.email or principal.actor_id,
        "{{user.actor_id}}": principal.actor_id,
    }
    result = value
    for marker, replacement in replacements.items():
        result = result.replace(marker, replacement)
    return result


def _is_self_value(value: str) -> bool:
    return value.strip().lower() in SELF_VALUES or "{{user." in value


def is_self_rule_value(value: str) -> bool:
    return _is_self_value(value)


def _owner_matches(owner: Any, principal: Principal | None) -> bool:
    if owner is None or principal is None:
        return False
    candidates = {principal.actor_id}
    if principal.email:
        candidates.add(principal.email)
    if principal.user_id is not None:
        candidates.add(str(principal.user_id))
    return str(owner) in candidates


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().replace(",", "."))
        except ValueError:
            return None
    return None


def rule_matches(rule: RowRule, record: Record, principal: Principal | None) -> bool:
    if rule.field in OWNER_FIELDS:
        if _is_self_value(rule.value):
            matched = _owner_matches(record.created_by, principal)
        else:
            matched = str(record.created_by or "") == substitute_rule_value(rule.value, principal)
        return not matched if rule.op == "ne" else matched
    actual = (record.data or {}).get(rule.field)
    expected = substitute_rule_value(rule.value, principal)
    if _is_self_value(rule.value) and principal is not None:
        if rule.value in {"{{user.id}}"}:
            expected = str(principal.user_id or "")
        elif rule.value in {"{{user.email}}"}:
            expected = principal.email or principal.actor_id
    if rule.op == "contains":
        if actual is None:
            return False
        return expected.lower() in str(actual).lower()
    if rule.op in {"eq", "ne"}:
        left_number = _numeric(actual)
        right_number = _numeric(expected)
        if left_number is not None and right_number is not None:
            matched = left_number == right_number
        else:
            matched = actual is not None and str(actual) == expected
        return not matched if rule.op == "ne" else matched
    left_number = _numeric(actual)
    right_number = _numeric(expected)
    if left_number is None or right_number is None:
        return False
    if rule.op == "gt":
        return left_number > right_number
    if rule.op == "gte":
        return left_number >= right_number
    if rule.op == "lt":
        return left_number < right_number
    return left_number <= right_number


def record_matches_groups(
    groups: list[list[RowRule]],
    record: Record,
    principal: Principal | None,
) -> bool:
    if not groups:
        return False
    return any(
        all(rule_matches(rule, record, principal) for rule in group)
        for group in groups
    )


async def ensure_record_allowed(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    record: Record,
    *,
    operation: str,
    write: bool = False,
) -> None:
    groups = await row_rule_groups(session, principal, collection, write=write)
    if groups is None:
        return
    if record_matches_groups(groups, record, principal):
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}:record:{record.id}",
        reason="Запись вне области доступа",
        details={"code": "FORBIDDEN", "record_id": record.id},
    )
    raise Forbidden(
        "Запись вне области доступа",
        details={"collection": collection.slug, "record_id": record.id},
    )


async def permission_flags(
    session: AsyncSession,
    principal: Principal,
) -> dict[int, tuple[bool, bool]] | None:
    if principal.is_superadmin:
        return None
    if principal.scopes is not None:
        collection_rows = list((await session.scalars(select(Collection))).all())
        return {
            int(collection.id): (
                principal.has_scope(f"records:read:{collection.slug}")
                or principal.has_scope(f"records:write:{collection.slug}"),
                principal.has_scope(f"records:write:{collection.slug}"),
            )
            for collection in collection_rows
        }
    if principal.user_id is None:
        return {}
    flags: dict[int, tuple[bool, bool]] = {}
    permission_rows = (await session.scalars(
        select(CollectionPermission).where(CollectionPermission.user_id == principal.user_id),
    )).all()
    for row in permission_rows:
        flags[int(row.collection_id)] = (bool(row.can_read or row.can_write), bool(row.can_write))
    roles = list(
        (await session.scalars(
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == principal.user_id),
        )).all(),
    )
    collections = list((await session.scalars(select(Collection))).all())
    for role in roles:
        for item in role.permissions or []:
            if not isinstance(item, dict):
                continue
            slug = str(item.get("collection") or "")
            can_write = bool(item.get("can_write", False))
            can_read = bool(item.get("can_read", False)) or can_write
            if not can_read and not can_write:
                continue
            for collection in collections:
                if slug not in {collection.slug, "*"}:
                    continue
                current = flags.get(int(collection.id), (False, False))
                flags[int(collection.id)] = (
                    current[0] or can_read,
                    current[1] or can_write,
                )
    return flags


async def visible_collection_ids(session: AsyncSession, principal: Principal) -> set[int] | None:
    if principal.is_superadmin:
        return None
    if principal.scopes is not None:
        if principal.has_scope("records:read:*") or principal.has_scope("records:write:*"):
            return None
        rows = list((await session.scalars(select(Collection))).all())
        return {
            int(row.id)
            for row in rows
            if principal.has_scope(f"records:read:{row.slug}")
            or principal.has_scope(f"records:write:{row.slug}")
        }
    if principal.user_id is None:
        return set()
    flags = await permission_flags(session, principal)
    assert flags is not None
    return {collection_id for collection_id, (can_read, can_write) in flags.items() if can_read or can_write}


def required_scope_for_request(method: str, path: str) -> str | None:
    segments = [segment for segment in path.strip("/").split("/") if segment]
    if len(segments) < 2 or segments[0] != "api":
        return None
    resource = segments[1]
    upper_method = method.upper()
    if resource == "auth":
        return None
    if resource in {"keys", "users", "roles", "backups", "migrations"}:
        return "admin:*"
    if resource == "settings":
        return None if upper_method == "GET" else "admin:*"
    if resource == "audit":
        return "audit:read"
    if resource == "modules":
        return "schema:read" if upper_method == "GET" else "admin:*"
    if resource == "jobs":
        return "crm:jobs:read" if upper_method == "GET" else "crm:jobs:write"
    if resource == "notifications":
        return "crm:timeline:read" if upper_method == "GET" else "crm:timeline:write"
    if resource == "crm" and len(segments) >= 3:
        families = {
            "contacts": "contacts",
            "companies": "companies",
            "deals": "deals",
            "pipelines": "pipelines",
            "tasks": "tasks",
            "reminders": "tasks",
            "timeline": "timeline",
            "comments": "timeline",
            "notifications": "timeline",
            "attachments": "attachments",
            "imports": "imports",
            "export": "imports",
            "duplicates": "dedup",
            "merges": "dedup",
            "webhooks": "webhooks",
            "webhook-deliveries": "webhooks",
            "automations": "automations",
            "automation-runs": "automations",
            "reports": "reports",
        }
        family = families.get(segments[2])
        if family is not None:
            action = "read" if upper_method == "GET" else "write"
            if segments[2] == "attachments" and segments[-1] == "download-link":
                action = "read"
            return f"crm:{family}:{action}"
    if resource in {"navigation", "catalog", "meta"}:
        return "schema:read"
    if resource == "drafts":
        if upper_method == "GET":
            return "schema:read"
        if segments[-1] in {"apply", "reject"}:
            return "schema:apply"
        return "schema:draft"
    if resource == "schema":
        return "schema:draft"
    if resource == "collections":
        if len(segments) <= 3:
            return "schema:read"
        slug = segments[2]
        tail = segments[3]
        if tail == "aggregate":
            return f"records:read:{slug}"
        if tail == "board":
            return f"records:read:{slug}"
        if tail == "views":
            return "views:read" if upper_method == "GET" else "views:write"
        if tail == "versions" or tail == "rollback":
            if tail == "rollback" and upper_method != "GET":
                return "schema:draft"
            return "schema:read"
        if tail == "records":
            if upper_method == "GET":
                return f"records:read:{slug}"
            if upper_method == "DELETE":
                return f"records:delete:{slug}"
            return f"records:write:{slug}"
    return None


def require_request_scope(principal: Principal, request: Request) -> str | None:
    if principal.scopes is None:
        return None
    required = required_scope_for_request(request.method, request.url.path)
    if required is not None and not principal.has_scope(required):
        raise ForbiddenScope(
            "Недостаточно прав ключа агента",
            details={
                "required_scope": required,
                "scopes": sorted(principal.scopes),
            },
        )
    return required


async def require_read(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    *,
    operation: str,
) -> None:
    if await can_read(session, principal, collection):
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Нет доступа к разделу",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        f"Нет доступа к разделу «{collection.name}»",
        details={"collection": collection.slug},
    )


async def require_write(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    *,
    operation: str,
) -> None:
    if await can_write(session, principal, collection):
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Нет права на изменение раздела",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        f"Нет права на изменение раздела «{collection.name}»",
        details={"collection": collection.slug},
    )


async def require_manage(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    *,
    operation: str,
) -> None:
    if await can_manage(session, principal, collection):
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Нет права на управление разделом",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        f"Нет права на управление разделом «{collection.name}»",
        details={"collection": collection.slug},
    )


async def require_superadmin(
    ctx: AppContext,
    principal: Principal,
    *,
    operation: str,
    target: str | None = None,
) -> None:
    if principal.is_superadmin or principal.scopes is not None:
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=target,
        reason="Требуются права супер-администратора",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden("Требуются права супер-администратора")
