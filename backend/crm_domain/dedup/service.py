from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import MergeConflict, NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_domain.attachments.models import Attachment
from crm_domain.common import clean_mapping, clean_tags, iso, paginate, run_idempotent
from crm_domain.contacts.models import Company, Contact
from crm_domain.contacts.service import serialize_company, serialize_contact
from crm_domain.deals.models import Deal
from crm_domain.dedup.models import MergeHistory
from crm_domain.tasks.models import Task
from crm_domain.timeline.models import Activity, Comment, Notification

ENTITY_TYPES = frozenset({"contact", "company"})
FIELD_RULES = frozenset({"primary", "duplicate"})
CONTACT_MERGE_FIELDS = (
    "name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "external_id",
    "position",
    "owner",
    "company_id",
)
COMPANY_MERGE_FIELDS = (
    "name",
    "domain",
    "email",
    "phone",
    "external_id",
    "owner",
    "description",
)
DEFAULT_THRESHOLD = 0.85
PHONE_PATTERN = re.compile(r"[^0-9]+")
NAME_PATTERN = re.compile(r"[^0-9a-zа-яё]+")


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def normalize_email(value: str | None) -> str:
    return (value or "").strip().lower()


def normalize_phone(value: str | None) -> str:
    digits = PHONE_PATTERN.sub("", value or "")
    return digits[-10:] if len(digits) > 10 else digits


def normalize_name(value: str | None) -> str:
    return NAME_PATTERN.sub(" ", (value or "").strip().lower()).strip()


def normalize_domain(value: str | None) -> str:
    cleaned = (value or "").strip().lower()
    for prefix in ("https://", "http://"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
    cleaned = cleaned.split("/", 1)[0]
    if cleaned.startswith("www."):
        cleaned = cleaned[4:]
    return cleaned


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


class _Groups:
    def __init__(self, size: int) -> None:
        self._parent = list(range(size))
        self._reasons: dict[int, set[str]] = {}

    def find(self, index: int) -> int:
        while self._parent[index] != index:
            self._parent[index] = self._parent[self._parent[index]]
            index = self._parent[index]
        return index

    def union(self, left: int, right: int, reason: str) -> None:
        root_left = self.find(left)
        root_right = self.find(right)
        if root_left == root_right:
            self._reasons.setdefault(root_left, set()).add(reason)
            return
        self._parent[root_right] = root_left
        reasons = self._reasons.pop(root_right, set())
        self._reasons.setdefault(root_left, set()).update(reasons)
        self._reasons[root_left].add(reason)

    def components(self) -> list[tuple[list[int], set[str]]]:
        buckets: dict[int, list[int]] = {}
        for index in range(len(self._parent)):
            buckets.setdefault(self.find(index), []).append(index)
        result: list[tuple[list[int], set[str]]] = []
        for root, members in buckets.items():
            if len(members) < 2:
                continue
            reasons = self._reasons.get(root, set())
            result.append((members, reasons))
        return result


def _contact_candidates(
    contacts: list[Contact],
    threshold: float,
) -> _Groups:
    groups = _Groups(len(contacts))
    key_indexes: dict[tuple[str, str], int] = {}
    for index, contact in enumerate(contacts):
        keys: list[tuple[str, str]] = []
        email = normalize_email(contact.email)
        if email:
            keys.append(("email", email))
        phone = normalize_phone(contact.phone)
        if phone:
            keys.append(("phone", phone))
        if contact.external_id:
            keys.append(("external_id", contact.external_id.strip().lower()))
        name = normalize_name(contact.name)
        if name and contact.company_id is not None:
            keys.append(("name_company", f"{name}:{contact.company_id}"))
        for key in keys:
            existing = key_indexes.get(key)
            if existing is None:
                key_indexes[key] = index
            else:
                groups.union(existing, index, f"{key[0]}:{key[1]}")
    for left in range(len(contacts)):
        for right in range(left + 1, len(contacts)):
            left_contact = contacts[left]
            right_contact = contacts[right]
            if (
                left_contact.company_id is not None
                and left_contact.company_id == right_contact.company_id
            ):
                ratio = _similarity(
                    normalize_name(left_contact.name),
                    normalize_name(right_contact.name),
                )
                if ratio >= threshold:
                    groups.union(left, right, f"name_similarity:{ratio:.2f}")
    return groups


def _company_candidates(
    companies: list[Company],
    threshold: float,
) -> _Groups:
    groups = _Groups(len(companies))
    key_indexes: dict[tuple[str, str], int] = {}
    for index, company in enumerate(companies):
        keys: list[tuple[str, str]] = []
        domain = normalize_domain(company.domain)
        if domain:
            keys.append(("domain", domain))
        email = normalize_email(company.email)
        if email:
            keys.append(("email", email))
        phone = normalize_phone(company.phone)
        if phone:
            keys.append(("phone", phone))
        if company.external_id:
            keys.append(("external_id", company.external_id.strip().lower()))
        for key in keys:
            existing = key_indexes.get(key)
            if existing is None:
                key_indexes[key] = index
            else:
                groups.union(existing, index, f"{key[0]}:{key[1]}")
    for left in range(len(companies)):
        for right in range(left + 1, len(companies)):
            ratio = _similarity(
                normalize_name(companies[left].name),
                normalize_name(companies[right].name),
            )
            if ratio >= threshold:
                groups.union(left, right, f"name_similarity:{ratio:.2f}")
    return groups


async def find_duplicates(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    entity_type: str,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    if entity_type not in ENTITY_TYPES:
        raise ValidationError(
            "Неизвестный тип сущности для поиска дублей",
            details={"entity_type": entity_type, "available": sorted(ENTITY_TYPES)},
        )
    if threshold < 0 or threshold > 1:
        raise ValidationError(
            "Порог схожести должен быть от 0 до 1",
            details={"threshold": threshold},
        )
    result: list[dict[str, Any]] = []
    if entity_type == "contact":
        contacts = list(
            (await session.scalars(
                select(Contact)
                .where(Contact.deleted_at.is_(None), Contact.merged_into_id.is_(None))
                .order_by(Contact.id),
            )).all(),
        )
        contact_groups = _contact_candidates(contacts, threshold)
        for members, reasons in contact_groups.components():
            ordered_contacts = sorted(members, key=lambda index: contacts[index].id)
            result.append(
                {
                    "items": [serialize_contact(contacts[index]) for index in ordered_contacts],
                    "matched": sorted(reasons),
                },
            )
    else:
        companies = list(
            (await session.scalars(
                select(Company)
                .where(Company.deleted_at.is_(None), Company.merged_into_id.is_(None))
                .order_by(Company.id),
            )).all(),
        )
        company_groups = _company_candidates(companies, threshold)
        for members, reasons in company_groups.components():
            ordered_companies = sorted(members, key=lambda index: companies[index].id)
            result.append(
                {
                    "items": [serialize_company(companies[index]) for index in ordered_companies],
                    "matched": sorted(reasons),
                },
            )
    result.sort(key=lambda group: group["items"][0]["id"])
    return {
        "entity_type": entity_type,
        "threshold": threshold,
        "groups": result,
        "total": len(result),
    }


def _serialize_merge(entry: MergeHistory) -> dict[str, Any]:
    return {
        "id": entry.id,
        "entity_type": entry.entity_type,
        "primary_id": entry.primary_id,
        "duplicate_id": entry.duplicate_id,
        "field_rules": dict(entry.field_rules or {}),
        "merged_fields": dict(entry.merged_fields or {}),
        "moved": dict(entry.moved or {}),
        "actor_type": entry.actor_type,
        "actor_id": entry.actor_id,
        "created_at": iso(entry.created_at),
    }


def _parse_field_rules(entity_type: str, raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("Правила полей должны быть объектом", details={"field": "field_rules"})
    allowed = set(CONTACT_MERGE_FIELDS if entity_type == "contact" else COMPANY_MERGE_FIELDS) | {
        "tags",
        "custom_fields",
    }
    rules: dict[str, str] = {}
    for raw_field, raw_rule in raw.items():
        field = str(raw_field)
        if field not in allowed:
            raise ValidationError(
                f"Поле «{field}» нельзя слить",
                details={"field": field, "available": sorted(allowed)},
            )
        rule = str(raw_rule)
        if rule not in FIELD_RULES:
            raise ValidationError(
                "Правило поля должно быть primary или duplicate",
                details={"field": field, "rule": raw_rule, "available": sorted(FIELD_RULES)},
            )
        rules[field] = rule
    return rules


async def _merge_contact(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    primary: Contact,
    duplicate: Contact,
    rules: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    before = serialize_contact(primary)
    merged: dict[str, Any] = {}
    for field in CONTACT_MERGE_FIELDS:
        rule = rules.get(field)
        primary_value = getattr(primary, field)
        duplicate_value = getattr(duplicate, field)
        if rule == "duplicate":
            setattr(primary, field, duplicate_value)
        elif rule == "primary":
            continue
        elif _empty(primary_value) and not _empty(duplicate_value):
            setattr(primary, field, duplicate_value)
    tags = list(dict.fromkeys([*(primary.tags or []), *(duplicate.tags or [])]))
    primary.tags = clean_tags(tags)
    custom = {**(duplicate.custom_fields or {}), **(primary.custom_fields or {})}
    primary.custom_fields = clean_mapping(custom, "custom_fields")
    primary.updated_at = utcnow()
    after = serialize_contact(primary)
    for field in CONTACT_MERGE_FIELDS:
        if before.get(field) != after.get(field):
            merged[field] = {"before": before.get(field), "after": after.get(field)}
    if before.get("tags") != after.get("tags"):
        merged["tags"] = {"before": before.get("tags"), "after": after.get("tags")}
    if before.get("custom_fields") != after.get("custom_fields"):
        merged["custom_fields"] = {
            "before": before.get("custom_fields"),
            "after": after.get("custom_fields"),
        }
    moved: dict[str, Any] = {}
    moved["deals"] = await _move_collection(
        session,
        Deal,
        Deal.contact_id,
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["tasks"] = await _move_collection(
        session,
        Task,
        Task.contact_id,
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["activities"] = await _move_entity(
        session,
        Activity,
        "contact",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["comments"] = await _move_entity(
        session,
        Comment,
        "contact",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["attachments"] = await _move_entity(
        session,
        Attachment,
        "contact",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["notifications"] = await _move_entity(
        session,
        Notification,
        "contact",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    duplicate.merged_into_id = primary.id
    duplicate.deleted_at = utcnow()
    duplicate.deleted_by = principal.actor_id
    duplicate.updated_at = utcnow()
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.contact.merge",
        target=f"crm_contact:{primary.id}",
        details={
            "primary_id": primary.id,
            "duplicate_id": duplicate.id,
            "merged_fields": merged,
            "moved": moved,
        },
    )
    return merged, moved


async def _merge_company(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    primary: Company,
    duplicate: Company,
    rules: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    del ctx
    before = serialize_company(primary)
    merged: dict[str, Any] = {}
    for field in COMPANY_MERGE_FIELDS:
        rule = rules.get(field)
        primary_value = getattr(primary, field)
        duplicate_value = getattr(duplicate, field)
        if rule == "duplicate":
            setattr(primary, field, duplicate_value)
        elif rule == "primary":
            continue
        elif _empty(primary_value) and not _empty(duplicate_value):
            setattr(primary, field, duplicate_value)
    tags = list(dict.fromkeys([*(primary.tags or []), *(duplicate.tags or [])]))
    primary.tags = clean_tags(tags)
    custom = {**(duplicate.custom_fields or {}), **(primary.custom_fields or {})}
    primary.custom_fields = clean_mapping(custom, "custom_fields")
    primary.updated_at = utcnow()
    after = serialize_company(primary)
    for field in COMPANY_MERGE_FIELDS:
        if before.get(field) != after.get(field):
            merged[field] = {"before": before.get(field), "after": after.get(field)}
    if before.get("tags") != after.get("tags"):
        merged["tags"] = {"before": before.get("tags"), "after": after.get("tags")}
    if before.get("custom_fields") != after.get("custom_fields"):
        merged["custom_fields"] = {
            "before": before.get("custom_fields"),
            "after": after.get("custom_fields"),
        }
    moved: dict[str, Any] = {}
    moved["contacts"] = await _move_collection(
        session,
        Contact,
        Contact.company_id,
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["deals"] = await _move_collection(
        session,
        Deal,
        Deal.company_id,
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["tasks"] = await _move_collection(
        session,
        Task,
        Task.company_id,
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["activities"] = await _move_entity(
        session,
        Activity,
        "company",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["comments"] = await _move_entity(
        session,
        Comment,
        "company",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["attachments"] = await _move_entity(
        session,
        Attachment,
        "company",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    moved["notifications"] = await _move_entity(
        session,
        Notification,
        "company",
        duplicate.id,
        primary.id,
        primary.tenant_id,
    )
    duplicate.merged_into_id = primary.id
    duplicate.deleted_at = utcnow()
    duplicate.deleted_by = principal.actor_id
    duplicate.updated_at = utcnow()
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.company.merge",
        target=f"crm_company:{primary.id}",
        details={
            "primary_id": primary.id,
            "duplicate_id": duplicate.id,
            "merged_fields": merged,
            "moved": moved,
        },
    )
    return merged, moved


async def _move_collection(
    session: AsyncSession,
    model: Any,
    column: Any,
    duplicate_id: int,
    primary_id: int,
    tenant_id: int,
) -> int:
    result = await session.execute(
        update(model)
        .where(column == duplicate_id, model.tenant_id == tenant_id)
        .values({column.key: primary_id}),
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def _move_entity(
    session: AsyncSession,
    model: Any,
    entity_type: str,
    duplicate_id: int,
    primary_id: int,
    tenant_id: int,
) -> int:
    result = await session.execute(
        update(model)
        .where(
            model.entity_type == entity_type,
            model.entity_id == duplicate_id,
            model.tenant_id == tenant_id,
        )
        .values(entity_id=primary_id),
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def merge_duplicates(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    entity_type: str,
    primary_id: int,
    duplicate_id: int,
    field_rules: Any = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        if entity_type not in ENTITY_TYPES:
            raise ValidationError(
                "Неизвестный тип сущности для слияния",
                details={"entity_type": entity_type, "available": sorted(ENTITY_TYPES)},
            )
        if primary_id == duplicate_id:
            raise MergeConflict(
                "Нельзя объединить запись саму с собой",
                details={"primary_id": primary_id, "duplicate_id": duplicate_id},
            )
        rules = _parse_field_rules(entity_type, field_rules)
        primary: Any
        duplicate: Any
        if entity_type == "contact":
            primary = await session.get(Contact, primary_id)
            duplicate = await session.get(Contact, duplicate_id)
        else:
            primary = await session.get(Company, primary_id)
            duplicate = await session.get(Company, duplicate_id)
        if primary is None or duplicate is None:
            raise NotFound(
                "Запись для слияния не найдена",
                details={"primary_id": primary_id, "duplicate_id": duplicate_id},
            )
        if getattr(primary, "deleted_at", None) is not None or primary.merged_into_id is not None:
            raise MergeConflict(
                "Основная запись удалена или уже объединена",
                details={"primary_id": primary_id},
            )
        if getattr(duplicate, "deleted_at", None) is not None or duplicate.merged_into_id is not None:
            raise MergeConflict(
                "Запись-дубль удалена или уже объединена",
                details={"duplicate_id": duplicate_id},
            )
        if primary.tenant_id != duplicate.tenant_id:
            raise MergeConflict(
                "Нельзя объединить записи разных тенантов",
                details={"primary_id": primary_id, "duplicate_id": duplicate_id},
            )
        if entity_type == "contact":
            merged, moved = await _merge_contact(
                session,
                ctx,
                principal,
                primary,
                duplicate,
                rules,
            )
        else:
            merged, moved = await _merge_company(
                session,
                ctx,
                principal,
                primary,
                duplicate,
                rules,
            )
        history = MergeHistory(
            tenant_id=principal.tenant_id,
            entity_type=entity_type,
            primary_id=primary_id,
            duplicate_id=duplicate_id,
            field_rules=rules,
            merged_fields=merged,
            moved=moved,
            actor_type=principal.actor_type,
            actor_id=principal.actor_id,
        )
        session.add(history)
        await session.flush()
        response = _serialize_merge(history)
        await session.refresh(primary)
        if entity_type == "contact":
            response["primary"] = serialize_contact(primary)
        else:
            response["primary"] = serialize_company(primary)
        response["duplicate"] = {"id": duplicate_id, "deleted": True, "merged_into_id": primary_id}
        return response, str(history.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.dedup.merge",
        idempotency_key=idempotency_key,
        payload={
            "entity_type": entity_type,
            "primary_id": primary_id,
            "duplicate_id": duplicate_id,
            "field_rules": field_rules,
        },
        resource_type="crm_merge",
        operation="crm.merge.create",
        target=f"crm_merge:{entity_type}:{primary_id}",
        action=action,
    )


async def list_merges(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(MergeHistory)
    if entity_type:
        if entity_type not in ENTITY_TYPES:
            raise ValidationError(
                "Неизвестный тип сущности",
                details={"entity_type": entity_type, "available": sorted(ENTITY_TYPES)},
            )
        statement = statement.where(MergeHistory.entity_type == entity_type)
    if entity_id is not None:
        statement = statement.where(
            or_(
                MergeHistory.primary_id == entity_id,
                MergeHistory.duplicate_id == entity_id,
            ),
        )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=MergeHistory.id,
        secret="crm-merges",
        scope="crm.merges.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [_serialize_merge(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }
