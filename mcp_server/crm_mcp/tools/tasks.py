from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..errors import raise_tool_error
from ..service.base import CrmService


def register(mcp: FastMCP, service: CrmService) -> None:
    @mcp.tool(description="Задачи с выборками all, mine, overdue, today.")
    async def list_tasks(
        view: Annotated[
            str | None,
            Field(description="Выборка: all, mine, overdue, today"),
        ] = None,
        assignee: Annotated[str | None, Field(description="Исполнитель")] = None,
        status: Annotated[str | None, Field(description="Статус: open, done, cancelled")] = None,
        priority: Annotated[str | None, Field(description="Приоритет: low, normal, high")] = None,
        contact_id: Annotated[int | None, Field(description="Контакт")] = None,
        company_id: Annotated[int | None, Field(description="Компания")] = None,
        deal_id: Annotated[int | None, Field(description="Сделка")] = None,
        q: Annotated[str | None, Field(description="Поиск по названию и описанию")] = None,
        trash: Annotated[bool, Field(description="Показать удалённые задачи")] = False,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_tasks(
            view=view,
            assignee=assignee,
            status=status,
            priority=priority,
            contact_id=contact_id,
            company_id=company_id,
            deal_id=deal_id,
            q=q,
            trash=trash,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Задача по идентификатору с напоминаниями.")
    async def get_task(
        task_id: Annotated[int, Field(description="Идентификатор задачи")],
    ) -> dict[str, Any]:
        return await service.get_task(task_id)

    @mcp.tool(description="Создать задачу; можно задать срок и напоминание remind_at.")
    async def create_task(
        data: Annotated[dict[str, Any], Field(description="Поля задачи")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности: повтор не создаёт дубль"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_task(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Обновить задачу, статус или напоминание.")
    async def update_task(
        task_id: Annotated[int, Field(description="Идентификатор задачи")],
        data: Annotated[dict[str, Any], Field(description="Изменяемые поля задачи")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.update_task(task_id, data, idempotency_key=idempotency_key)

    @mcp.tool(description="Мягко удалить задачу; требуется confirm=true.")
    async def delete_task(
        task_id: Annotated[int, Field(description="Идентификатор задачи")],
        confirm: Annotated[bool, Field(description="Подтверждение удаления")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для удаления задачи требуется confirm=true",
                {"task_id": task_id},
            )
        return await service.delete_task(task_id)

    @mcp.tool(description="Восстановить задачу из корзины.")
    async def restore_task(
        task_id: Annotated[int, Field(description="Идентификатор задачи")],
    ) -> dict[str, Any]:
        return await service.restore_task(task_id)

    @mcp.tool(description="Напоминания задач.")
    async def list_reminders(
        task_id: Annotated[int | None, Field(description="Задача")] = None,
        status: Annotated[str | None, Field(description="Статус: pending, sent, cancelled")] = None,
        cursor: Annotated[str | None, Field(description="Курсор следующей страницы")] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        return await service.list_reminders(
            task_id=task_id,
            status=status,
            cursor=cursor,
            limit=limit,
        )

    @mcp.tool(description="Создать напоминание задачи (канал in_app).")
    async def create_reminder(
        data: Annotated[dict[str, Any], Field(description="Поля напоминания")],
        idempotency_key: Annotated[
            str | None,
            Field(description="Ключ идемпотентности"),
        ] = None,
    ) -> dict[str, Any]:
        return await service.create_reminder(data, idempotency_key=idempotency_key)

    @mcp.tool(description="Отменить напоминание задачи; требуется confirm=true.")
    async def delete_reminder(
        reminder_id: Annotated[int, Field(description="Идентификатор напоминания")],
        confirm: Annotated[bool, Field(description="Подтверждение отмены")] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise_tool_error(
                "CONFIRMATION_REQUIRED",
                "Для отмены напоминания требуется confirm=true",
                {"reminder_id": reminder_id},
            )
        return await service.delete_reminder(reminder_id)
