from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from crm_core.api.deps import Ctx, PrincipalDep, SessionDep
from crm_domain.contacts import service as contacts_service

router = APIRouter(tags=["crm-contacts"], prefix="/api/crm")


@router.get("/contacts")
async def list_contacts(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    q: str | None = None,
    company_id: int | None = None,
    owner: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await contacts_service.list_contacts(
        session,
        ctx,
        principal,
        q=q,
        company_id=company_id,
        owner=owner,
        tag=tag,
        trash=trash,
        cursor=cursor,
        limit=limit,
    )


@router.post("/contacts", status_code=201)
async def create_contact(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await contacts_service.create_contact(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/contacts/{contact_id}")
async def get_contact(
    contact_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    del ctx, principal
    contact = await contacts_service.get_contact(session, contact_id)
    return contacts_service.serialize_contact(contact)


@router.patch("/contacts/{contact_id}")
async def update_contact(
    contact_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await contacts_service.update_contact(
        session,
        ctx,
        principal,
        contact_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(
    contact_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await contacts_service.delete_contact(
        session,
        ctx,
        principal,
        contact_id,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/contacts/{contact_id}/restore")
async def restore_contact(
    contact_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await contacts_service.restore_contact(session, ctx, principal, contact_id)


@router.get("/companies")
async def list_companies(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    q: str | None = None,
    owner: str | None = None,
    tag: str | None = None,
    trash: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return await contacts_service.list_companies(
        session,
        ctx,
        principal,
        q=q,
        owner=owner,
        tag=tag,
        trash=trash,
        cursor=cursor,
        limit=limit,
    )


@router.post("/companies", status_code=201)
async def create_company(
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await contacts_service.create_company(
        session,
        ctx,
        principal,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("/companies/{company_id}")
async def get_company(
    company_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    del ctx, principal
    company = await contacts_service.get_company(session, company_id)
    return contacts_service.serialize_company(company)


@router.patch("/companies/{company_id}")
async def update_company(
    company_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    payload: Annotated[dict[str, Any], Body()],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await contacts_service.update_company(
        session,
        ctx,
        principal,
        company_id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.delete("/companies/{company_id}", status_code=204)
async def delete_company(
    company_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> None:
    await contacts_service.delete_company(
        session,
        ctx,
        principal,
        company_id,
        idempotency_key=idempotency_key,
    )
    return None


@router.post("/companies/{company_id}/restore")
async def restore_company(
    company_id: int,
    ctx: Ctx,
    session: SessionDep,
    principal: PrincipalDep,
) -> dict[str, Any]:
    return await contacts_service.restore_company(session, ctx, principal, company_id)
