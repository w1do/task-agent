from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(
        description=(
            'Реестр модулей полей: активные типы полей, версии, конфигурация и отклонённые '
            'модули.'
        ),
    )
    async def list_modules() -> dict[str, Any]:
        return await service.list_modules()

    @mcp.tool(
        description="""Пересканировать каталог модулей полей и обновить реестр в ядре.""",
    )
    async def rescan_modules(
        confirm: Annotated[
            bool,
            Field(description="Подтверждение пересканирования каталога модулей"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.rescan_modules(confirm=confirm)

    @mcp.tool(
        description="""Зарегистрировать модуль поля по имени каталога и вернуть его статус.""",
    )
    async def register_module(
        name: str,
        confirm: Annotated[
            bool,
            Field(description="Подтверждение регистрации модуля"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.register_module(name, confirm=confirm)

    @mcp.tool(
        description="""Подтвердить доверие модулю поля по текущему хэшу файлов.""",
    )
    async def trust_module(
        name: str,
        confirm: Annotated[
            bool,
            Field(description="Подтверждение доверия модулю"),
        ] = False,
    ) -> dict[str, Any]:
        return await service.trust_module(name, confirm=confirm)
