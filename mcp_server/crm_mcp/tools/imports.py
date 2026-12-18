from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Запустить импорт CSV/XLSX контактов, компаний или сделок с маппингом.")
    async def import_start(
        entity_type: Annotated[str, Field(description="Тип сущности: contact, company, deal")],
        filename: Annotated[str, Field(description="Имя файла .csv или .xlsx")],
        content_base64: Annotated[str, Field(description="Содержимое файла в base64")],
        mapping: Annotated[dict[str, Any], Field(description="Маппинг колонок на поля сущности")],
        mode: Annotated[str | None, Field(description="Режим: create или upsert")] = None,
        upsert_key: Annotated[
            str | None,
            Field(description="Ключ upsert: email, phone или external_id"),
        ] = None,
        dry_run: Annotated[bool, Field(description="Проверить без записи")] = False,
    ) -> dict[str, Any]:
        return await service.import_start(
            entity_type=entity_type,
            filename=filename,
            content_base64=content_base64,
            mapping=mapping,
            mode=mode,
            upsert_key=upsert_key,
            dry_run=dry_run,
        )

    @mcp.tool(description="Статус и построчный отчёт ошибок задачи импорта.")
    async def import_status(
        import_id: Annotated[int, Field(description="Идентификатор задачи импорта")],
    ) -> dict[str, Any]:
        return await service.import_status(import_id)

    @mcp.tool(description="Экспорт выборки контактов, компаний или сделок в CSV или XLSX.")
    async def export(
        entity_type: Annotated[str, Field(description="Тип сущности: contact, company, deal")],
        format: Annotated[str, Field(description="Формат: csv или xlsx")] = "csv",
        q: Annotated[str | None, Field(description="Поиск")] = None,
        owner: Annotated[str | None, Field(description="Владелец")] = None,
        tag: Annotated[str | None, Field(description="Тег")] = None,
        company_id: Annotated[int | None, Field(description="Компания")] = None,
        contact_id: Annotated[int | None, Field(description="Контакт")] = None,
        pipeline_id: Annotated[int | None, Field(description="Воронка")] = None,
        stage_id: Annotated[int | None, Field(description="Стадия")] = None,
        status: Annotated[str | None, Field(description="Статус сделки")] = None,
    ) -> dict[str, Any]:
        filters: dict[str, Any] = {
            "q": q,
            "owner": owner,
            "tag": tag,
            "company_id": company_id,
            "contact_id": contact_id,
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
            "status": status,
        }
        return await service.export(
            entity_type=entity_type,
            export_format=format,
            filters=filters,
        )
