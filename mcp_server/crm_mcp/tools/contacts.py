from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def _require_confirm(confirm: bool, label: str, entity_id: int) -> None:
    if not confirm:
        raise_tool_error(
            "CONFIRMATION_REQUIRED",
            f"Для удаления {label} требуется confirm=true",
            {"entity_id": entity_id},
        )


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Контакты с поиском, фильтрами и курсорной пагинацией.")
    async def list_contacts(
        q: Annotated[str | None, Field(description="Поиск по имени, email и телефону")] = None,
        company_id: Annotated[int | None, Field(description="Компания контакта")] = None,
        owner: Annotated[str | None, Field(description="Владелец контакта")] = None,
        tag: Annotated[str | None, Field(description="Тег контакта")] = None,
        trash: Annotated[bool, Field(description="Показать удалённые контакты")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_contacts(
            q=q,
            company_id=company_id,
            owner=owner,
            tag=tag,
            trash=trash,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Контакт по идентификатору.")
    async def get_contact(
        contact_id: Annotated[int, Field(description="Идентификатор контакта")],
    ) -> dict[str, Any]:
        return await service.get_contact(contact_id)

    @mcp.tool(description="Создать контакт; значения валидируются ядром.")
    async def create_contact(
        data: Annotated[dict[str, Any], Field(description="Поля контакта")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_contact(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Частично обновить контакт.")
    async def update_contact(
        contact_id: Annotated[int, Field(description="Идентификатор контакта")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля контакта")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не меняет дважды"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_contact(
            contact_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Мягко удалить контакт; требуется confirm=true.")
    async def delete_contact(
        contact_id: Annotated[int, Field(description="Идентификатор контакта")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        _require_confirm(confirm, "контакта", contact_id)
        return await service.delete_contact(contact_id)

    @mcp.tool(description="Восстановить контакт из корзины.")
    async def restore_contact(
        contact_id: Annotated[int, Field(description="Идентификатор контакта")],
    ) -> dict[str, Any]:
        return await service.restore_contact(contact_id)

    @mcp.tool(description="Компании с поиском, фильтрами и курсорной пагинацией.")
    async def list_companies(
        q: Annotated[str | None, Field(description="Поиск по названию, домену, email и телефону")] = None,
        owner: Annotated[str | None, Field(description="Владелец компании")] = None,
        tag: Annotated[str | None, Field(description="Тег компании")] = None,
        trash: Annotated[bool, Field(description="Показать удалённые компании")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_companies(
            q=q,
            owner=owner,
            tag=tag,
            trash=trash,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Компания по идентификатору.")
    async def get_company(
        company_id: Annotated[int, Field(description="Идентификатор компании")],
    ) -> dict[str, Any]:
        return await service.get_company(company_id)

    @mcp.tool(description="Создать компанию.")
    async def create_company(
        data: Annotated[dict[str, Any], Field(description="Поля компании")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_company(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Частично обновить компанию.")
    async def update_company(
        company_id: Annotated[int, Field(description="Идентификатор компании")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля компании")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не меняет дважды"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_company(
            company_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(description="Мягко удалить компанию; требуется confirm=true.")
    async def delete_company(
        company_id: Annotated[int, Field(description="Идентификатор компании")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        _require_confirm(confirm, "компании", company_id)
        return await service.delete_company(company_id)

    @mcp.tool(description="Восстановить компанию из корзины.")
    async def restore_company(
        company_id: Annotated[int, Field(description="Идентификатор компании")],
    ) -> dict[str, Any]:
        return await service.restore_company(company_id)
