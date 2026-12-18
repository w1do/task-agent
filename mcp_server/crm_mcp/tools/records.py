from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def _expand_values(expand: list[str] | str | None) -> list[str] | None:
    if expand is None:
        return None
    values = [expand] if isinstance(expand, str) else expand
    result: list[str] = []
    for item in values:
        for token in str(item).split(","):
            cleaned = token.strip()
            if cleaned:
                result.append(cleaned)
    return result or None


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Записи коллекции с фильтрами, поиском, сортировкой и курсорной пагинацией.""",
    )
    async def list_records(
        slug: str,
        filters: Annotated[
            list[str] | None,
            Field(description="Фильтры key:op:value, op = eq|ne|contains|gt|gte|lt|lte"),
        ] = None,
        q: Annotated[str | None, Field(description="Полнотекстовый поиск по данным записи")] = None,
        sort: Annotated[
            str | None,
            Field(description="Сортировка: ключи через запятую, '-' — убывание"),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        expand: Annotated[
            list[str] | str | None,
            Field(description="Поля-связи для раскрытия: ref, ref_many, lookup, rollup"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.list_records(
            slug,
            filters=filters,
            q=q,
            sort=sort,
            cursor=cursor,
            limit=limit,
            trash=False,
            expand=_expand_values(expand),
        )

    @mcp.tool(
        description="""Одна запись коллекции по идентификатору.""",
    )
    async def get_record(
        slug: str,
        record_id: int,
        expand: Annotated[
            list[str] | str | None,
            Field(description="Поля-связи для раскрытия: ref, ref_many, lookup, rollup"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.get_record(slug, record_id, expand=_expand_values(expand))

    @mcp.tool(
        description="""Создать запись в коллекции; значения валидируются модулями полей.""",
    )
    async def create_record(
        slug: str,
        data: dict[str, Any],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор с тем же ключом не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_record(
            slug,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(
        description="""Частично обновить запись: меняются только переданные поля.""",
    )
    async def update_record(
        slug: str,
        record_id: int,
        data: dict[str, Any],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор с тем же ключом не меняет запись дважды"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_record(
            slug,
            record_id,
            data,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(
        description="""Мягко удалить запись коллекции: она уходит в корзину и скрывается из списков.

        Требуется confirm=true; без него возвращается CONFIRMATION_REQUIRED.
        """,
    )
    async def delete_record(
        slug: str,
        record_id: int,
        confirm: Annotated[
            bool,
            Field(description="Подтверждение удаления записи; обязательно true"),
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления записи требуется confirm=true",
                {"collection": slug, "record_id": record_id},
            )
        return await service.delete_record(slug, record_id)

    @mcp.tool(
        description=(
            "Создать несколько записей одной операцией: mode=atomic все или ничего, "
            "mode=partial — отчёт по каждой."
        ),
    )
    async def bulk_create_records(
        slug: str,
        records: Annotated[
            list[dict[str, Any]],
            Field(description="Список данных записей для создания"),
        ],
        mode: Annotated[
            Literal["atomic", "partial"],
            Field(description="Режим: atomic — всё или ничего, partial — построчный отчёт"),
        ] = "atomic",
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности всей операции"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.bulk_create_records(
            slug,
            records,
            mode=mode,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(
        description=(
            "Обновить несколько записей одной операцией: mode=atomic все или ничего, "
            "mode=partial — отчёт по каждой."
        ),
    )
    async def bulk_update_records(
        slug: str,
        items: Annotated[
            list[dict[str, Any]] | None,
            Field(description="Список объектов {id, data} для обновления"),
        ] = None,
        records: Annotated[
            list[dict[str, Any]] | None,
            Field(description="Синоним items: список объектов {id, data}"),
        ] = None,
        mode: Annotated[
            Literal["atomic", "partial"],
            Field(description="Режим: atomic — всё или ничего, partial — построчный отчёт"),
        ] = "atomic",
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности всей операции"),
        ] = None,
    ) -> dict[str, Any]:
        if items is None and records is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте items или records",
                {"items": None, "records": None},
            )
        if items is not None and records is not None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте только одно из items или records",
                {"items": "list", "records": "list"},
            )
        return await service.bulk_update_records(
            slug,
            items if items is not None else records or [],
            mode=mode,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(
        description=(
            "Удалить несколько записей одной операцией: mode=atomic все или ничего, "
            "mode=partial — отчёт по каждой."
        ),
    )
    async def bulk_delete_records(
        slug: str,
        record_ids: Annotated[
            list[int] | None,
            Field(description="Идентификаторы записей для удаления"),
        ] = None,
        ids: Annotated[
            list[int] | None,
            Field(description="Синоним record_ids: идентификаторы записей"),
        ] = None,
        mode: Annotated[
            Literal["atomic", "partial"],
            Field(description="Режим: atomic — всё или ничего, partial — построчный отчёт"),
        ] = "atomic",
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности всей операции"),
        ] = None,
    ) -> dict[str, Any]:
        if record_ids is None and ids is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте record_ids или ids",
                {"record_ids": None, "ids": None},
            )
        if record_ids is not None and ids is not None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Передайте только одно из record_ids или ids",
                {"record_ids": "list", "ids": "list"},
            )
        return await service.bulk_delete_records(
            slug,
            record_ids if record_ids is not None else ids or [],
            mode=mode,
            idempotency_key=idempotency_key,
        )

    @mcp.tool(
        description="""Записи корзины коллекции с фильтрами, поиском, сортировкой и курсорной пагинацией.""",
    )
    async def list_trash(
        slug: str,
        filters: Annotated[
            list[str] | None,
            Field(description="Фильтры key:op:value, op = eq|ne|contains|gt|gte|lt|lte"),
        ] = None,
        q: Annotated[str | None, Field(description="Полнотекстовый поиск по данным записи")] = None,
        sort: Annotated[
            str | None,
            Field(description="Сортировка: ключи через запятую, '-' — убывание"),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        expand: Annotated[
            list[str] | str | None,
            Field(description="Поля-связи для раскрытия: ref, ref_many, lookup, rollup"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.list_records(
            slug,
            filters=filters,
            q=q,
            sort=sort,
            cursor=cursor,
            limit=limit,
            trash=True,
            expand=_expand_values(expand),
        )

    @mcp.tool(
        description="""Агрегации count/sum/avg/min/max по полям с фильтрами и группировкой.""",
    )
    async def aggregate_records(
        slug: str,
        metrics: Annotated[
            list[str] | None,
            Field(description="Метрики: count, count:поле, sum:поле, avg:поле, min:поле, max:поле"),
        ] = None,
        group_by: Annotated[
            str | None,
            Field(description="Поле группировки; одно поле схемы"),
        ] = None,
        bucket: Annotated[
            str | None,
            Field(description="Интервал для даты: day или month"),
        ] = None,
        filters: Annotated[
            list[str] | None,
            Field(description="Фильтры key:op:value, op = eq|ne|contains|gt|gte|lt|lte"),
        ] = None,
        q: Annotated[str | None, Field(description="Полнотекстовый поиск по данным записи")] = None,
    ) -> dict[str, Any]:
        return await service.aggregate_records(
            slug,
            metrics=metrics,
            group_by=group_by,
            bucket=bucket,
            filters=filters,
            q=q,
        )

    @mcp.tool(
        description="""Восстановить запись из корзины; проверяются уникальность и ссылки.""",
    )
    async def restore_record(slug: str, record_id: int) -> dict[str, Any]:
        return await service.restore_record(slug, record_id)

    @mcp.tool(
        description="""Окончательно удалить запись из корзины; требуется confirm=true.""",
    )
    async def purge_record(
        slug: str,
        record_id: int,
        confirm: Annotated[
            bool,
            Field(description="Подтверждение окончательного удаления записи"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.purge_record(slug, record_id, confirm=confirm)

    @mcp.tool(
        description="""История версий записи: значения до и после, автор, время, операция.""",
    )
    async def record_versions(
        slug: str,
        record_id: int,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.record_versions(
            slug,
            record_id,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(
        description="""Откатить запись к версии; требуется confirm=true, значения проверяются схемой.""",
    )
    async def rollback_record_version(
        slug: str,
        record_id: int,
        version: Annotated[int, Field(ge=1, description="Версия записи для отката")],
        confirm: Annotated[
            bool,
            Field(description="Подтверждение отката записи к версии"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.rollback_record_version(
            slug,
            record_id,
            version,
            confirm=confirm,
        )

    @mcp.tool(
        description="""Полнотекстовый поиск записей по одной или всем коллекциям одним запросом.""",
    )
    async def search_records(
        query: str,
        collections: Annotated[
            list[str] | None,
            Field(description="Слаги коллекций; по умолчанию поиск по всем коллекциям"),
        ] = None,
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 20,
    ) -> dict[str, Any]:
        return await service.search_records(
            query,
            collections=collections,
            cursor=cursor,
            limit=limit,
        )
