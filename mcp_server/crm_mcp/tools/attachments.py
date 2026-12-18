from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Загрузить вложение к контакту, компании, сделке или задаче (base64).")
    async def upload_attachment(
        entity_type: Annotated[str, Field(description="Тип сущности: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        filename: Annotated[str, Field(description="Имя файла с расширением")],
        content_base64: Annotated[str, Field(description="Содержимое файла в base64")],
        content_type: Annotated[str | None, Field(description="MIME-тип файла")] = None,
    ) -> dict[str, Any]:
        return await service.upload_attachment(
            entity_type=entity_type,
            entity_id=entity_id,
            filename=filename,
            content_type=content_type,
            content_base64=content_base64,
        )

    @mcp.tool(description="Вложения сущности с курсорной пагинацией.")
    async def list_attachments(
        entity_type: Annotated[str, Field(description="Тип сущности: contact, company, deal, task")],
        entity_id: Annotated[int, Field(description="Идентификатор сущности")],
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_attachments(
            entity_type=entity_type,
            entity_id=entity_id,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Удалить вложение; требуется confirm=true.")
    async def delete_attachment(
        attachment_id: Annotated[int, Field(description="Идентификатор вложения")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления вложения требуется confirm=true",
                {"attachment_id": attachment_id},
            )
        return await service.delete_attachment(attachment_id)

    @mcp.tool(description="Подписанная ссылка на скачивание вложения с ограничением по времени.")
    async def create_attachment_download_link(
        attachment_id: Annotated[int, Field(description="Идентификатор вложения")],
    ) -> dict[str, Any]:
        return await service.create_attachment_download_link(attachment_id)
