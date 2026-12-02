"""Tools for collections and their fields; every mutation goes through a draft."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from ..core_client import CoreClient
from ..errors import raise_tool_error
from .common import compact, create_draft_flow


class FieldInput(BaseModel):
    """Определение поля коллекции."""

    key: Annotated[str, Field(description="Ключ поля: латиница в snake_case, например amount")]
    label: Annotated[str, Field(description="Подпись поля в интерфейсе")]
    type: Annotated[str, Field(description="Имя модуля поля из реестра: text, number, phone, status, ...")]
    required: bool = False
    config: Annotated[dict[str, Any], Field(default_factory=dict, description="Конфигурация модуля поля")]
    order: Annotated[int | None, Field(default=None, description="Порядок поля; по умолчанию — по списку")]


def register(mcp: FastMCP, client: CoreClient) -> None:
    @mcp.tool()
    async def list_collections() -> dict[str, Any]:
        """Список коллекций ЦРМ: slug, название, версия схемы и поля."""
        return await client.request("GET", "/api/collections")

    @mcp.tool()
    async def get_collection_schema(slug: str) -> dict[str, Any]:
        """Полная JSON-схема коллекции: поля, типы, конфигурация модулей, представление и версия."""
        return await client.request("GET", f"/api/collections/{slug}")

    @mcp.tool()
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
        """Создать коллекцию (раздел ЦРМ). Возвращает черновик и превью для применения.

        Поля задаются списком объектов FieldInput; тип поля должен быть активным модулем
        (см. list_modules). Пункт меню добавляется отдельно через upsert_menu_item.
        """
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
            client,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def update_collection(
        slug: str,
        name: str | None = None,
        description: str | None = None,
        icon: str | None = None,
        view: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Изменить название, описание, иконку или представление коллекции (черновик + превью)."""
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
        if not operations:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Нечего изменять: укажите name, description, icon или view",
                {"slug": slug},
            )
        return await create_draft_flow(
            client,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def delete_collection(
        slug: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Удалить коллекцию вместе с её пунктами меню и записями.

        Деструктивно: применение требует apply_draft(confirm_destructive=true).
        """
        return await create_draft_flow(
            client,
            operations=[{"op": "delete_collection", "slug": slug}],
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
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
        """Добавить поле в коллекцию (черновик + превью). Тип поля — активный модуль поля."""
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
            client,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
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
        """Изменить поле: ключ, подпись, тип, обязательность, конфигурацию или порядок.

        Смена типа поля деструктивна: применение требует confirm_destructive=true.
        """
        changes = compact(
            new_key=new_key,
            label=label,
            type=type,
            required=required,
            config=config,
            order=order,
        )
        if not changes:
            raise_tool_error(
                "VALIDATION_ERROR",
                "Нечего изменять: укажите new_key, label, type, required, config или order",
                {"slug": slug, "field": key},
            )
        operations: list[dict[str, Any]] = [{"op": "update_field", "slug": slug, "key": key, **changes}]
        return await create_draft_flow(
            client,
            operations=operations,
            idempotency_key=idempotency_key,
            note=note,
        )

    @mcp.tool()
    async def remove_field(
        slug: str,
        key: str,
        idempotency_key: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Удалить поле коллекции. Деструктивно при наличии данных в поле."""
        return await create_draft_flow(
            client,
            operations=[{"op": "remove_field", "slug": slug, "key": key}],
            idempotency_key=idempotency_key,
            note=note,
        )
