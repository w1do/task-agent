from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from ..errors import raise_tool_error
from ..service.base import CrmService
from .common import compact, create_draft_flow


class FieldInput(BaseModel):
    key: Annotated[str, Field(description="Ключ поля: латиница в snake_case, например amount")]
    label: Annotated[str, Field(description="Подпись поля в интерфейсе")]
    type: Annotated[str, Field(description="Имя модуля поля из реестра: text, number, phone, status, ...")]
    required: bool = False
    config: Annotated[dict[str, Any], Field(default_factory=dict, description="Конфигурация модуля поля")]
    order: Annotated[int | None, Field(default=None, description="Порядок поля; по умолчанию — по списку")]


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description="""Список коллекций ЦРМ: slug, название, версия схемы и поля.""",
    )
    async def list_collections(
        cursor: Annotated[
            str | None,
            Field(description="Курсор следующей страницы из next_cursor предыдущего ответа"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_collections(cursor=cursor, limit=limit)

    @mcp.tool(
        description=(
            'Полная JSON-схема коллекции: поля, типы, конфигурация модулей, представление и '
            'версия.'
        ),
    )
    async def get_collection_schema(slug: str) -> dict[str, Any]:
        return await service.get_collection_schema(slug)

    @mcp.tool(
        description="""Создать коллекцию (раздел ЦРМ). Возвращает черновик и превью для применения.

        Поля задаются списком объектов FieldInput; тип поля должен быть активным модулем
        (см. list_modules). Пункт меню добавляется отдельно через upsert_menu_item.
        """,
    )
    async def create_collection(
        slug: str,
        name: str,
        fields: list[FieldInput] | None = None,
        description: str | None = None,
        icon: str | None = None,
        view: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        operations: list[dict[str, Any]] = [
            compact(
                op="create_collection",
                slug=slug,
                name=name,
                description=description,
                icon=icon,
                view=view,
                fields=[
                    compact(
                        key=item.key,
                        label=item.label,
                        type=item.type,
                        required=item.required,
                        config=item.config,
                        order=item.order,
                    )
                    for item in fields or []
                ],
            ),
        ]
        return await create_draft_flow(
            service,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description=(
            'Изменить название, описание, иконку или представление коллекции (черновик + превью).'
        ),
    )
    async def update_collection(
        slug: str,
        name: str | None = None,
        description: str | None = None,
        icon: str | None = None,
        view: dict[str, Any] | None = None,
        new_slug: str | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        operations: list[dict[str, Any]] = []
        if name is not None or description is not None or icon is not None:
            operations.append(
                compact(
                    op="update_collection",
                    slug=slug,
                    name=name,
                    description=description,
                    icon=icon,
                ),
            )
        if view is not None:
            operations.append({"op": "set_view", "slug": slug, "view": view})
        if new_slug is not None:
            operations.append({"op": "rename_collection", "slug": slug, "new_slug": new_slug})
        if not operations:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Нечего изменять: укажите name, description, icon, view или new_slug",
                {"slug": slug},
            )
        return await create_draft_flow(
            service,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Переименовать коллекцию: сменить slug.

        Значения записей сохраняются; ссылки меню и права переходят на новый slug. Изменение
        аддитивное и применяется без подтверждения.
        """,
    )
    async def rename_collection(
        slug: str,
        new_slug: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        return await create_draft_flow(
            service,
            operations=[{"op": "rename_collection", "slug": slug, "new_slug": new_slug}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Удалить коллекцию вместе с её пунктами меню и записями.

        Деструктивно: применение требует apply_draft(confirm_destructive=true). Перед удалением
        снимается снапшот записей коллекции.
        """,
    )
    async def delete_collection(
        slug: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        return await create_draft_flow(
            service,
            operations=[{"op": "delete_collection", "slug": slug}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Добавить поле в коллекцию (черновик + превью). Тип поля — активный модуль поля.""",
    )
    async def add_field(
        slug: str,
        key: str,
        label: str,
        type: str,
        required: bool = False,
        config: dict[str, Any] | None = None,
        order: int | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        operations: list[dict[str, Any]] = [
            compact(
                op="add_field",
                slug=slug,
                key=key,
                label=label,
                type=type,
                required=required,
                config=config,
                order=order,
            ),
        ]
        return await create_draft_flow(
            service,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Изменить поле: ключ, подпись, тип, обязательность, конфигурацию или порядок.

        Смена типа поля деструктивна: применение требует confirm_destructive=true. Значения
        мигрирует обработчик модуля; несконвертируемые значения при подтверждении сохраняются в
        снапшоте и заменяются null с записью в аудит.
        """,
    )
    async def update_field(
        slug: str,
        key: str,
        new_key: str | None = None,
        label: str | None = None,
        type: str | None = None,
        required: bool | None = None,
        config: dict[str, Any] | None = None,
        order: int | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        changes = compact(
            label=label,
            type=type,
            required=required,
            config=config,
            order=order,
        )
        if not changes and new_key is None:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Нечего изменять: укажите new_key, label, type, required, config или order",
                {"slug": slug, "field": key},
            )
        operations: list[dict[str, Any]] = []
        if new_key is not None:
            operations.append(
                {"op": "rename_field", "slug": slug, "key": key, "new_key": new_key},
            )
        if changes:
            target_key = new_key if new_key is not None else key
            operations.append(
                {"op": "update_field", "slug": slug, "key": target_key, **changes},
            )
        return await create_draft_flow(
            service,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Переименовать ключ поля и перенести значения записей на новый ключ.

        Изменение аддитивное: значения не теряются, подтверждение не требуется.
        """,
    )
    async def rename_field(
        slug: str,
        key: str,
        new_key: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        return await create_draft_flow(
            service,
            operations=[{"op": "rename_field", "slug": slug, "key": key, "new_key": new_key}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool(
        description="""Удалить поле коллекции и ключ поля из записей.

        Деструктивно: применение требует confirm_destructive=true. Перед удалением снимается
        снапшот записей коллекции.
        """,
    )
    async def remove_field(
        slug: str,
        key: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        return await create_draft_flow(
            service,
            operations=[{"op": "remove_field", "slug": slug, "key": key}],
            idempotency_key=idempotency_key,
            note=note,
        )
