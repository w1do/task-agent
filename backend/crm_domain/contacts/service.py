from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import InvalidReference, NotFound, ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_domain import events, hooks
from crm_domain.common import (
    clean_mapping,
    clean_tags,
    iso,
    lower_column,
    paginate,
    run_idempotent,
    tag_condition,
)
from crm_domain.contacts.models import Company, Contact

CONTACT_FIELDS = frozenset(
    {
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
    },
)
COMPANY_FIELDS = frozenset(
    {
        "name",
        "domain",
        "email",
        "phone",
        "external_id",
        "owner",
        "description",
        "tags",
        "custom_fields",
    },
)


def _text(value: Any, field: str, *, max_length: int, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValidationError(
                f"Поле «{field}» обязательно",
                details={"field": field},
            )
        return None
    if not isinstance(value, str):
        raise ValidationError(
            f"Поле «{field}» должно быть строкой",
            details={"field": field},
        )
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise ValidationError(
                f"Поле «{field}» обязательно",
                details={"field": field},
            )
        return None
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Поле «{field}» длиннее {max_length} символов",
            details={"field": field, "max_length": max_length},
        )
    return cleaned


def _int_or_none(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            f"Поле «{field}» должно быть целым числом",
            details={"field": field},
        )
    return value


def serialize_contact(contact: Contact) -> dict[str, Any]:
    name = contact.name
    if not name:
        joined = " ".join(part for part in (contact.first_name, contact.last_name) if part)
        name = joined or None
    return {
        "id": contact.id,
        "name": name,
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "email": contact.email,
        "phone": contact.phone,
        "external_id": contact.external_id,
        "position": contact.position,
        "owner": contact.owner,
        "company_id": contact.company_id,
        "tags": list(contact.tags or []),
        "custom_fields": dict(contact.custom_fields or {}),
        "created_at": iso(contact.created_at),
        "updated_at": iso(contact.updated_at),
        "deleted_at": iso(contact.deleted_at),
        "deleted_by": contact.deleted_by,
        "merged_into_id": contact.merged_into_id,
    }


def serialize_company(company: Company) -> dict[str, Any]:
    return {
        "id": company.id,
        "name": company.name,
        "domain": company.domain,
        "email": company.email,
        "phone": company.phone,
        "external_id": company.external_id,
        "owner": company.owner,
        "description": company.description,
        "tags": list(company.tags or []),
        "custom_fields": dict(company.custom_fields or {}),
        "created_at": iso(company.created_at),
        "updated_at": iso(company.updated_at),
        "deleted_at": iso(company.deleted_at),
        "deleted_by": company.deleted_by,
        "merged_into_id": company.merged_into_id,
    }


def _apply_contact_values(
    contact: Contact,
    payload: dict[str, Any],
    *,
    creating: bool,
) -> None:
    unknown = sorted(set(payload) - CONTACT_FIELDS)
    if unknown:
        raise ValidationError(
            "Неизвестные поля контакта",
            details={"fields": unknown, "available": sorted(CONTACT_FIELDS)},
        )
    if creating or "name" in payload:
        contact.name = _text(payload.get("name"), "name", max_length=300)
    if creating or "first_name" in payload:
        contact.first_name = _text(payload.get("first_name"), "first_name", max_length=200)
    if creating or "last_name" in payload:
        contact.last_name = _text(payload.get("last_name"), "last_name", max_length=200)
    if creating or "email" in payload:
        contact.email = _text(payload.get("email"), "email", max_length=320)
    if creating or "phone" in payload:
        contact.phone = _text(payload.get("phone"), "phone", max_length=80)
    if creating or "external_id" in payload:
        contact.external_id = _text(payload.get("external_id"), "external_id", max_length=200)
    if creating or "position" in payload:
        contact.position = _text(payload.get("position"), "position", max_length=200)
    if creating or "owner" in payload:
        contact.owner = _text(payload.get("owner"), "owner", max_length=200)
    if creating or "company_id" in payload:
        contact.company_id = _int_or_none(payload.get("company_id"), "company_id")
    if creating or "tags" in payload:
        contact.tags = clean_tags(payload.get("tags"))
    if creating or "custom_fields" in payload:
        contact.custom_fields = clean_mapping(payload.get("custom_fields"), "custom_fields")
    if not contact.name:
        joined = " ".join(part for part in (contact.first_name, contact.last_name) if part)
        contact.name = joined or None
    if not any((contact.name, contact.email, contact.phone)):
        raise ValidationError(
            "Укажите имя, email или телефон контакта",
            details={"fields": ["name", "email", "phone"]},
        )


def _apply_company_values(company: Company, payload: dict[str, Any], *, creating: bool) -> None:
    unknown = sorted(set(payload) - COMPANY_FIELDS)
    if unknown:
        raise ValidationError(
            "Неизвестные поля компании",
            details={"fields": unknown, "available": sorted(COMPANY_FIELDS)},
        )
    if creating or "name" in payload:
        company.name = _text(payload.get("name"), "name", max_length=300, required=True) or ""
    if creating or "domain" in payload:
        company.domain = _text(payload.get("domain"), "domain", max_length=255)
    if creating or "email" in payload:
        company.email = _text(payload.get("email"), "email", max_length=320)
    if creating or "phone" in payload:
        company.phone = _text(payload.get("phone"), "phone", max_length=80)
    if creating or "external_id" in payload:
        company.external_id = _text(payload.get("external_id"), "external_id", max_length=200)
    if creating or "owner" in payload:
        company.owner = _text(payload.get("owner"), "owner", max_length=200)
    if creating or "description" in payload:
        company.description = _text(payload.get("description"), "description", max_length=5000)
    if creating or "tags" in payload:
        company.tags = clean_tags(payload.get("tags"))
    if creating or "custom_fields" in payload:
        company.custom_fields = clean_mapping(payload.get("custom_fields"), "custom_fields")


async def get_company(
    session: AsyncSession,
    company_id: int,
    *,
    include_deleted: bool = False,
) -> Company:
    company = await session.get(Company, company_id)
    if company is None or (company.deleted_at is not None and not include_deleted):
        raise NotFound(f"Компания {company_id} не найдена", details={"company_id": company_id})
    return company


async def get_contact(
    session: AsyncSession,
    contact_id: int,
    *,
    include_deleted: bool = False,
) -> Contact:
    contact = await session.get(Contact, contact_id)
    if contact is None or (contact.deleted_at is not None and not include_deleted):
        raise NotFound(f"Контакт {contact_id} не найден", details={"contact_id": contact_id})
    return contact


async def ensure_company_exists(
    session: AsyncSession,
    company_id: int | None,
) -> None:
    if company_id is None:
        return
    company = await session.get(Company, company_id)
    if company is None or company.deleted_at is not None:
        raise InvalidReference(
            f"Компания {company_id} не найдена",
            details={"field": "company_id", "company_id": company_id},
        )


async def ensure_contact_exists(session: AsyncSession, contact_id: int | None) -> None:
    if contact_id is None:
        return
    contact = await session.get(Contact, contact_id)
    if contact is None or contact.deleted_at is not None:
        raise InvalidReference(
            f"Контакт {contact_id} не найден",
            details={"field": "contact_id", "contact_id": contact_id},
        )


async def _contact_query(
    session: AsyncSession,
    *,
    q: str | None,
    company_id: int | None,
    owner: str | None,
    tag: str | None,
    trash: bool,
) -> Any:
    statement = select(Contact)
    if trash:
        statement = statement.where(Contact.deleted_at.is_not(None))
    else:
        statement = statement.where(Contact.deleted_at.is_(None))
    if q:
        pattern = f"%{_escape(q).lower()}%"
        statement = statement.where(
            or_(
                lower_column(session, Contact.name).like(pattern, escape="\\"),
                lower_column(session, Contact.first_name).like(pattern, escape="\\"),
                lower_column(session, Contact.last_name).like(pattern, escape="\\"),
                lower_column(session, Contact.email).like(pattern, escape="\\"),
                lower_column(session, Contact.phone).like(pattern, escape="\\"),
            ),
        )
    if company_id is not None:
        statement = statement.where(Contact.company_id == company_id)
    if owner:
        statement = statement.where(Contact.owner == owner)
    if tag:
        statement = statement.where(tag_condition(Contact.tags, tag))
    return statement


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_contacts(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    q: str | None = None,
    company_id: int | None = None,
    owner: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    statement = await _contact_query(
        session,
        q=q,
        company_id=company_id,
        owner=owner,
        tag=tag,
        trash=trash,
    )
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Contact.id,
        secret="crm-contacts",
        scope="crm.contacts.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_contact(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def create_contact(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        contact = Contact(tenant_id=principal.tenant_id)
        _apply_contact_values(contact, payload, creating=True)
        if contact.company_id is not None:
            await ensure_company_exists(session, contact.company_id)
        if contact.owner is None:
            contact.owner = principal.email or principal.actor_id
        session.add(contact)
        await session.flush()
        response = serialize_contact(contact)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.contact.create",
            target=f"crm_contact:{contact.id}",
            details={"contact": response},
        )
        await events.emit(
            session,
            ctx,
            principal,
            "contact.created",
            {
                "entity_type": "contact",
                "entity_id": contact.id,
                "title": "Контакт создан",
                "data": {"contact_id": contact.id},
            },
        )
        return response, str(contact.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.contacts.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_contact",
        operation="crm.contact.create",
        target="crm_contact:new",
        action=action,
    )


async def update_contact(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    contact_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        contact = await get_contact(session, contact_id)
        before = serialize_contact(contact)
        _apply_contact_values(contact, payload, creating=False)
        if contact.company_id is not None:
            await ensure_company_exists(session, contact.company_id)
        contact.updated_at = utcnow()
        await session.flush()
        response = serialize_contact(contact)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.contact.update",
            target=f"crm_contact:{contact.id}",
            details=audit.record_diff(before, response),
        )
        await events.emit(
            session,
            ctx,
            principal,
            "contact.updated",
            {
                "entity_type": "contact",
                "entity_id": contact.id,
                "title": "Контакт изменён",
                "data": audit.record_diff(before, response),
            },
        )
        return response, str(contact.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.contacts.update",
        idempotency_key=idempotency_key,
        payload={"contact_id": contact_id, "data": payload},
        resource_type="crm_contact",
        operation="crm.contact.update",
        target=f"crm_contact:{contact_id}",
        action=action,
    )


async def delete_contact(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    contact_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        contact = await get_contact(session, contact_id)
        await hooks.check_delete_guards(session, ctx, "contact", contact_id)
        contact.deleted_at = utcnow()
        contact.deleted_by = principal.actor_id
        contact.updated_at = utcnow()
        await session.flush()
        response = {"deleted": True, "id": contact_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.contact.delete",
            target=f"crm_contact:{contact_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "contact.deleted",
            {
                "entity_type": "contact",
                "entity_id": contact_id,
                "title": "Контакт удалён",
                "data": {"contact_id": contact_id},
            },
        )
        return response, str(contact_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.contacts.delete",
        idempotency_key=idempotency_key,
        payload={"contact_id": contact_id},
        resource_type="crm_contact",
        operation="crm.contact.delete",
        target=f"crm_contact:{contact_id}",
        action=action,
    )


async def restore_contact(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    contact_id: int,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        contact = await get_contact(session, contact_id, include_deleted=True)
        if contact.deleted_at is None:
            return serialize_contact(contact), str(contact.id)
        contact.deleted_at = None
        contact.deleted_by = None
        contact.updated_at = utcnow()
        await session.flush()
        response = serialize_contact(contact)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.contact.restore",
            target=f"crm_contact:{contact_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "contact.restored",
            {
                "entity_type": "contact",
                "entity_id": contact_id,
                "title": "Контакт восстановлен",
                "data": {"contact_id": contact_id},
            },
        )
        return response, str(contact.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.contacts.restore",
        idempotency_key=None,
        payload={"contact_id": contact_id},
        resource_type="crm_contact",
        operation="crm.contact.restore",
        target=f"crm_contact:{contact_id}",
        action=action,
    )


async def _company_query(
    session: AsyncSession,
    *,
    q: str | None,
    owner: str | None,
    tag: str | None,
    trash: bool,
) -> Any:
    statement = select(Company)
    if trash:
        statement = statement.where(Company.deleted_at.is_not(None))
    else:
        statement = statement.where(Company.deleted_at.is_(None))
    if q:
        pattern = f"%{_escape(q).lower()}%"
        statement = statement.where(
            or_(
                lower_column(session, Company.name).like(pattern, escape="\\"),
                lower_column(session, Company.domain).like(pattern, escape="\\"),
                lower_column(session, Company.email).like(pattern, escape="\\"),
                lower_column(session, Company.phone).like(pattern, escape="\\"),
            ),
        )
    if owner:
        statement = statement.where(Company.owner == owner)
    if tag:
        statement = statement.where(tag_condition(Company.tags, tag))
    return statement


async def list_companies(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    *,
    q: str | None = None,
    owner: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    del ctx, principal
    statement = await _company_query(session, q=q, owner=owner, tag=tag, trash=trash)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=Company.id,
        secret="crm-companies",
        scope="crm.companies.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_company(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def create_company(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        company = Company(tenant_id=principal.tenant_id)
        _apply_company_values(company, payload, creating=True)
        if company.owner is None:
            company.owner = principal.email or principal.actor_id
        session.add(company)
        await session.flush()
        response = serialize_company(company)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.company.create",
            target=f"crm_company:{company.id}",
            details={"company": response},
        )
        await events.emit(
            session,
            ctx,
            principal,
            "company.created",
            {
                "entity_type": "company",
                "entity_id": company.id,
                "title": "Компания создана",
                "data": {"company_id": company.id},
            },
        )
        return response, str(company.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.companies.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_company",
        operation="crm.company.create",
        target="crm_company:new",
        action=action,
    )


async def update_company(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    company_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        company = await get_company(session, company_id)
        before = serialize_company(company)
        _apply_company_values(company, payload, creating=False)
        company.updated_at = utcnow()
        await session.flush()
        response = serialize_company(company)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.company.update",
            target=f"crm_company:{company.id}",
            details=audit.record_diff(before, response),
        )
        await events.emit(
            session,
            ctx,
            principal,
            "company.updated",
            {
                "entity_type": "company",
                "entity_id": company.id,
                "title": "Компания изменена",
                "data": audit.record_diff(before, response),
            },
        )
        return response, str(company.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.companies.update",
        idempotency_key=idempotency_key,
        payload={"company_id": company_id, "data": payload},
        resource_type="crm_company",
        operation="crm.company.update",
        target=f"crm_company:{company_id}",
        action=action,
    )


async def delete_company(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    company_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        company = await get_company(session, company_id)
        await hooks.check_delete_guards(session, ctx, "company", company_id)
        company.deleted_at = utcnow()
        company.deleted_by = principal.actor_id
        company.updated_at = utcnow()
        await session.flush()
        response = {"deleted": True, "id": company_id}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.company.delete",
            target=f"crm_company:{company_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "company.deleted",
            {
                "entity_type": "company",
                "entity_id": company_id,
                "title": "Компания удалена",
                "data": {"company_id": company_id},
            },
        )
        return response, str(company_id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.companies.delete",
        idempotency_key=idempotency_key,
        payload={"company_id": company_id},
        resource_type="crm_company",
        operation="crm.company.delete",
        target=f"crm_company:{company_id}",
        action=action,
    )


async def restore_company(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    company_id: int,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        company = await get_company(session, company_id, include_deleted=True)
        if company.deleted_at is None:
            return serialize_company(company), str(company.id)
        company.deleted_at = None
        company.deleted_by = None
        company.updated_at = utcnow()
        await session.flush()
        response = serialize_company(company)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.company.restore",
            target=f"crm_company:{company_id}",
        )
        await events.emit(
            session,
            ctx,
            principal,
            "company.restored",
            {
                "entity_type": "company",
                "entity_id": company_id,
                "title": "Компания восстановлена",
                "data": {"company_id": company_id},
            },
        )
        return response, str(company.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.companies.restore",
        idempotency_key=None,
        payload={"company_id": company_id},
        resource_type="crm_company",
        operation="crm.company.restore",
        target=f"crm_company:{company_id}",
        action=action,
    )
