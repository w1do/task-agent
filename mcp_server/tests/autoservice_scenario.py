from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol

WON_STAGE = "Выдано"
LOST_STAGE = "Отказ"


class ScenarioError(AssertionError):
    pass


class ToolClient(Protocol):
    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]: ...

    async def call_error(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]: ...


CreateScopedKey = Callable[[str, list[str]], Awaitable[str]]
OpenScopedClient = Callable[[str], AbstractAsyncContextManager[ToolClient]]


def expect(condition: Any, message: str) -> None:
    if not condition:
        raise ScenarioError(message)


def error_code(payload: dict[str, Any]) -> str:
    error = payload.get("error") if isinstance(payload, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    expect(isinstance(code, str) and code, f"в ошибке нет кода: {payload}")
    return str(code)


def error_details(payload: dict[str, Any]) -> dict[str, Any]:
    error = payload.get("error") if isinstance(payload, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    expect(isinstance(details, dict), f"в ошибке нет details: {payload}")
    return dict(details or {})


async def apply_schema_draft(
    client: ToolClient,
    operations: list[dict[str, Any]],
    key: str,
) -> int:
    created = await client.call(
        "create_draft",
        {"operations": operations, "idempotency_key": key},
    )
    draft = created["draft"]
    expect(created.get("applied") is False, f"черновик {key} применился без apply")
    expect(
        created["preview"]["classification"] == "additive",
        f"черновик {key}: классификация {created['preview']['classification']}, "
        f"ошибки {created['preview']['errors']}",
    )
    preview = await client.call("preview_draft", {"draft_id": draft["id"]})
    expect(
        preview["preview"]["classification"] == "additive",
        f"черновик {key}: превью {preview['preview']['classification']}",
    )
    expect(not preview["preview"]["errors"], f"черновик {key}: ошибки {preview['preview']['errors']}")
    applied = await client.call("apply_draft", {"draft_id": draft["id"]})
    expect(applied.get("applied") is True, f"черновик {key} не применён")
    return int(draft["id"])


def schema_operations() -> list[tuple[str, list[dict[str, Any]]]]:
    clients = {
        "op": "create_collection",
        "slug": "clients",
        "name": "Клиенты",
        "fields": [
            {"key": "name", "label": "Имя", "type": "text", "required": True},
            {"key": "phone", "label": "Телефон", "type": "phone"},
            {"key": "email", "label": "Email", "type": "text"},
        ],
    }
    cars = {
        "op": "create_collection",
        "slug": "cars",
        "name": "Автомобили",
        "fields": [
            {
                "key": "vin",
                "label": "VIN",
                "type": "text",
                "required": True,
                "config": {"unique": True},
            },
            {"key": "brand", "label": "Марка", "type": "text"},
            {"key": "model", "label": "Модель", "type": "text"},
            {
                "key": "client",
                "label": "Клиент",
                "type": "ref",
                "required": True,
                "config": {"target": "clients", "on_delete": "restrict"},
            },
        ],
    }
    work_orders = {
        "op": "create_collection",
        "slug": "work-orders",
        "name": "Заказ-наряды",
        "fields": [
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {
                "key": "client",
                "label": "Клиент",
                "type": "ref",
                "required": True,
                "config": {"target": "clients", "on_delete": "restrict"},
            },
            {
                "key": "car",
                "label": "Автомобиль",
                "type": "ref",
                "required": True,
                "config": {"target": "cars", "on_delete": "restrict"},
            },
            {
                "key": "status",
                "label": "Статус",
                "type": "status",
                "required": True,
                "config": {
                    "options": [
                        {"value": "new", "label": "Новый"},
                        {"value": "in_progress", "label": "В работе"},
                        {"value": "done", "label": "Готово"},
                    ],
                },
            },
            {"key": "amount", "label": "Сумма", "type": "number"},
            {
                "key": "owner_name",
                "label": "Владелец",
                "type": "lookup",
                "config": {"ref": "client", "field": "name"},
            },
        ],
    }
    parts = {
        "op": "create_collection",
        "slug": "parts",
        "name": "Запчасти",
        "fields": [
            {"key": "title", "label": "Название", "type": "text", "required": True},
            {"key": "article", "label": "Артикул", "type": "text"},
            {"key": "price", "label": "Цена", "type": "number"},
            {
                "key": "work_order",
                "label": "Заказ-наряд",
                "type": "ref",
                "config": {"target": "work-orders", "on_delete": "set_null"},
            },
        ],
    }
    return [
        ("autoservice-schema-clients", [clients]),
        ("autoservice-schema-cars", [cars]),
        ("autoservice-schema-work-orders", [work_orders]),
        ("autoservice-schema-parts", [parts]),
    ]


async def create_schema(client: ToolClient) -> None:
    for key, operations in schema_operations():
        await apply_schema_draft(client, operations, key)


async def run_autoservice_scenario(
    client: ToolClient,
    *,
    create_scoped_key: CreateScopedKey,
    open_scoped_client: OpenScopedClient,
) -> dict[str, Any]:
    await create_schema(client)

    client_record = await client.call(
        "create_record",
        {
            "slug": "clients",
            "data": {"name": "Иван Петров", "phone": "+79990000001", "email": "ivan@example.com"},
            "idempotency_key": "autoservice-client-1",
        },
    )
    repeated = await client.call(
        "create_record",
        {
            "slug": "clients",
            "data": {"name": "Иван Петров", "phone": "+79990000001", "email": "ivan@example.com"},
            "idempotency_key": "autoservice-client-1",
        },
    )
    expect(repeated["id"] == client_record["id"], "idempotency_key не предотвратил дубль клиента")
    client_id = int(client_record["id"])

    car_record = await client.call(
        "create_record",
        {
            "slug": "cars",
            "data": {
                "vin": "XW8ZZZ61ZJG000001",
                "brand": "Hyundai",
                "model": "Solaris",
                "client": client_id,
            },
            "idempotency_key": "autoservice-car-1",
        },
    )
    car_id = int(car_record["id"])

    duplicate_vin = await client.call_error(
        "create_record",
        {
            "slug": "cars",
            "data": {"vin": "XW8ZZZ61ZJG000001", "brand": "Hyundai", "model": "Solaris", "client": client_id},
        },
    )
    expect(error_code(duplicate_vin) == "VALIDATION_ERROR", f"дубль VIN: {duplicate_vin}")
    expect("vin" in error_details(duplicate_vin).get("fields", {}), f"ошибка VIN: {duplicate_vin}")

    work_order = await client.call(
        "create_record",
        {
            "slug": "work-orders",
            "data": {
                "title": "Ремонт Solaris",
                "client": client_id,
                "car": car_id,
                "status": "new",
                "amount": 4500000,
            },
            "idempotency_key": "autoservice-work-order-1",
        },
    )
    work_order_id = int(work_order["id"])
    expect(work_order["data"]["owner_name"] == "Иван Петров", f"lookup владельца: {work_order['data']}")

    updated = await client.call(
        "update_record",
        {
            "slug": "work-orders",
            "record_id": work_order_id,
            "data": {"status": "in_progress", "amount": 4800000},
            "idempotency_key": "autoservice-work-order-1-update",
        },
    )
    expect(updated["data"]["status"] == "in_progress", f"правка статуса: {updated['data']}")
    expect(updated["data"]["amount"] == 4800000, f"правка суммы: {updated['data']}")
    expect(updated["data"]["owner_name"] == "Иван Петров", f"lookup после правки: {updated['data']}")

    part_titles = [
        "Фильтр масляный",
        "Колодки тормозные",
        "Свечи зажигания",
        "Ремень ГРМ",
        "Антифриз",
    ]
    created_parts = await client.call(
        "bulk_create_records",
        {
            "slug": "parts",
            "records": [
                {
                    "title": title,
                    "article": f"ART-{index + 1:03d}",
                    "price": 1000 * (index + 1),
                    "work_order": work_order_id,
                }
                for index, title in enumerate(part_titles)
            ],
            "mode": "atomic",
            "idempotency_key": "autoservice-parts-bulk",
        },
    )
    expect(created_parts["mode"] == "atomic", f"bulk mode: {created_parts}")
    expect(created_parts["total"] == 5, f"bulk total: {created_parts}")
    expect(created_parts["succeeded"] == 5, f"bulk succeeded: {created_parts}")
    expect(created_parts["failed"] == 0, f"bulk failed: {created_parts}")
    part_ids = [int(item["record"]["id"]) for item in created_parts["results"]]

    paginated_ids: list[int] = []
    cursor: str | None = None
    pages = 0
    while True:
        arguments: dict[str, Any] = {"slug": "parts", "limit": 2}
        if cursor is not None:
            arguments["cursor"] = cursor
        page = await client.call("list_records", arguments)
        pages += 1
        expect(page["total"] == 5, f"пагинация parts total: {page['total']}")
        paginated_ids.extend(int(item["id"]) for item in page["items"])
        cursor = page.get("next_cursor")
        if cursor is None:
            break
    expect(pages == 3, f"пагинация parts страниц: {pages}")
    expect(sorted(paginated_ids) == sorted(part_ids), "курсорная пагинация потеряла записи")

    found = await client.call(
        "search_records",
        {"query": "Solaris", "collections": ["cars", "work-orders"]},
    )
    expect(found["total"] == 2, f"поиск Solaris total: {found['total']}")
    expect(
        {int(item["id"]) for item in found["items"]} == {car_id, work_order_id},
        f"поиск Solaris items: {found['items']}",
    )

    restricted = await client.call_error(
        "delete_record",
        {"slug": "clients", "record_id": client_id, "confirm": True},
    )
    expect(error_code(restricted) == "RECORD_IN_USE", f"on_delete restrict: {restricted}")
    references = error_details(restricted).get("references", [])
    expect(
        any(
            isinstance(item, dict)
            and item.get("collection") == "cars"
            and item.get("field") == "client"
            for item in references
        ),
        f"on_delete restrict references: {restricted}",
    )
    still_there = await client.call("list_records", {"slug": "clients"})
    expect(still_there["total"] == 1, f"клиент удалён при restrict: {still_there}")

    deleted_part_id = part_ids[0]
    deleted = await client.call(
        "delete_record",
        {"slug": "parts", "record_id": deleted_part_id, "confirm": True},
    )
    expect(deleted.get("deleted") is True, f"soft delete parts: {deleted}")
    after_delete = await client.call("list_records", {"slug": "parts"})
    expect(after_delete["total"] == 4, f"parts после удаления: {after_delete['total']}")
    trash = await client.call("list_trash", {"slug": "parts"})
    expect(trash["total"] == 1, f"корзина parts: {trash['total']}")
    expect(int(trash["items"][0]["id"]) == deleted_part_id, "удалённая запись не в корзине")
    restored = await client.call(
        "restore_record",
        {"slug": "parts", "record_id": deleted_part_id},
    )
    expect(int(restored["id"]) == deleted_part_id, f"restore parts: {restored}")
    after_restore = await client.call("list_records", {"slug": "parts"})
    expect(after_restore["total"] == 5, f"parts после восстановления: {after_restore['total']}")

    company = await client.call(
        "create_company",
        {
            "data": {"name": "ООО Ромашка", "domain": "romashka.ru", "tags": ["vip"]},
            "idempotency_key": "autoservice-company-1",
        },
    )
    company_id = int(company["id"])
    contact = await client.call(
        "create_contact",
        {
            "data": {
                "first_name": "Иван",
                "last_name": "Петров",
                "email": "ivan.petrov@example.com",
                "phone": "+79990000003",
                "company_id": company_id,
            },
            "idempotency_key": "autoservice-contact-1",
        },
    )
    contact_id = int(contact["id"])
    expect(contact["name"] == "Иван Петров", f"контакт: {contact}")
    second_contact = await client.call(
        "create_contact",
        {
            "data": {
                "first_name": "Мария",
                "last_name": "Сидорова",
                "email": "maria@example.com",
                "phone": "+79990000004",
            },
            "idempotency_key": "autoservice-contact-2",
        },
    )
    second_contact_id = int(second_contact["id"])
    updated_contact = await client.call(
        "update_contact",
        {
            "contact_id": contact_id,
            "data": {"position": "Владелец"},
            "idempotency_key": "autoservice-contact-1-update",
        },
    )
    expect(updated_contact["position"] == "Владелец", f"правка контакта: {updated_contact}")

    first_page = await client.call("list_contacts", {"limit": 1})
    expect(first_page["total"] == 2, f"list_contacts total: {first_page['total']}")
    expect(first_page["next_cursor"] is not None, "list_contacts не отдал next_cursor")
    second_page = await client.call(
        "list_contacts",
        {"limit": 1, "cursor": first_page["next_cursor"]},
    )
    expect(second_page["next_cursor"] is None, "list_contacts не завершил пагинацию")
    expect(
        {int(item["id"]) for item in first_page["items"] + second_page["items"]}
        == {contact_id, second_contact_id},
        "пагинация контактов потеряла записи",
    )

    deleted_contact = await client.call(
        "delete_contact",
        {"contact_id": second_contact_id, "confirm": True},
    )
    expect(deleted_contact.get("deleted") is True, f"удаление контакта: {deleted_contact}")
    contacts_after_delete = await client.call("list_contacts", {})
    expect(contacts_after_delete["total"] == 1, f"контакты после удаления: {contacts_after_delete['total']}")
    contacts_trash = await client.call("list_contacts", {"trash": True})
    expect(contacts_trash["total"] == 1, f"корзина контактов: {contacts_trash['total']}")
    restored_contact = await client.call("restore_contact", {"contact_id": second_contact_id})
    expect(int(restored_contact["id"]) == second_contact_id, f"восстановление контакта: {restored_contact}")
    contacts_after_restore = await client.call("list_contacts", {})
    expect(contacts_after_restore["total"] == 2, f"контакты после восстановления: {contacts_after_restore}")

    stage_names = ["Заявка", "Диагностика", "В работе", "Готово", WON_STAGE, LOST_STAGE]
    stage_kinds = ["open", "open", "open", "open", "won", "lost"]
    probabilities = [10, 30, 60, 90, 100, 0]
    pipeline = await client.call(
        "create_pipeline",
        {
            "data": {
                "name": "Ремонт",
                "stages": [
                    {
                        "name": name,
                        "kind": stage_kinds[index],
                        "probability": probabilities[index],
                    }
                    for index, name in enumerate(stage_names)
                ],
            },
            "idempotency_key": "autoservice-pipeline-repair",
        },
    )
    pipeline_id = int(pipeline["id"])
    stages = {stage["name"]: int(stage["id"]) for stage in pipeline["stages"]}
    expect(set(stages) == set(stage_names), f"стадии воронки: {sorted(stages)}")
    transitions = [
        {"from": stages["Заявка"], "to": stages["Диагностика"]},
        {"from": stages["Диагностика"], "to": stages["В работе"]},
        {"from": stages["В работе"], "to": stages["Готово"]},
        {"from": stages["Готово"], "to": stages[WON_STAGE]},
        {"from": stages["Готово"], "to": stages[LOST_STAGE]},
    ]
    updated_pipeline = await client.call(
        "update_pipeline",
        {
            "pipeline_id": pipeline_id,
            "data": {"transitions": transitions, "auto_transitions": False},
            "idempotency_key": "autoservice-pipeline-repair-transitions",
        },
    )
    expect(updated_pipeline["auto_transitions"] is False, "автопереходы не выключены")
    expect(len(updated_pipeline["transitions"]) == len(transitions), "правила переходов не сохранены")

    async def create_deal(title: str, amount_minor: int, key: str) -> int:
        deal = await client.call(
            "create_deal",
            {
                "data": {
                    "title": title,
                    "pipeline_id": pipeline_id,
                    "contact_id": contact_id,
                    "company_id": company_id,
                    "amount_minor": amount_minor,
                    "currency": "RUB",
                },
                "idempotency_key": key,
            },
        )
        expect(int(deal["stage_id"]) == stages["Заявка"], f"сделка {title} не в первой стадии: {deal}")
        return int(deal["id"])

    async def move_deal(
        deal_id: int,
        target: str,
        key: str,
        *,
        lost_reason: str | None = None,
    ) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "deal_id": deal_id,
            "stage_id": stages[target],
            "idempotency_key": key,
        }
        if lost_reason is not None:
            arguments["lost_reason"] = lost_reason
        return await client.call("change_deal_stage", arguments)

    first_deal_id = await create_deal("Ремонт Hyundai Solaris", 4500000, "autoservice-deal-1")
    forbidden = await client.call_error(
        "change_deal_stage",
        {
            "deal_id": first_deal_id,
            "stage_id": stages["Готово"],
            "idempotency_key": "autoservice-deal-1-forbidden",
        },
    )
    expect(
        error_code(forbidden) == "INVALID_STAGE_TRANSITION",
        f"запрещённый переход: {forbidden}",
    )
    unchanged = await client.call("get_deal", {"deal_id": first_deal_id})
    expect(int(unchanged["stage_id"]) == stages["Заявка"], "стадия изменилась после запрета")
    for index, target in enumerate(["Диагностика", "В работе", "Готово", WON_STAGE]):
        moved = await move_deal(first_deal_id, target, f"autoservice-deal-1-{index}")
        expect(int(moved["stage_id"]) == stages[target], f"переход сделки 1 в {target}: {moved}")
    expect(moved["status"] == "won", f"статус выигранной сделки: {moved['status']}")
    history = await client.call("deal_stage_history", {"deal_id": first_deal_id})
    expect(history["total"] >= 5, f"история стадий сделки 1: {history['total']}")

    second_deal_id = await create_deal("Ремонт Kia Rio", 1200000, "autoservice-deal-2")
    for index, target in enumerate(["Диагностика", "В работе", "Готово"]):
        await move_deal(second_deal_id, target, f"autoservice-deal-2-{index}")

    third_deal_id = await create_deal("Ремонт Lada Vesta", 300000, "autoservice-deal-3")
    for index, target in enumerate(["Диагностика", "В работе", "Готово"]):
        await move_deal(third_deal_id, target, f"autoservice-deal-3-{index}")
    lost = await move_deal(
        third_deal_id,
        LOST_STAGE,
        "autoservice-deal-3-lost",
        lost_reason="Клиент отказался",
    )
    expect(lost["status"] == "lost", f"статус отказа: {lost['status']}")

    task = await client.call(
        "create_task",
        {
            "data": {
                "title": "Заказать запчасти для Solaris",
                "deal_id": first_deal_id,
                "contact_id": contact_id,
                "assignee": "agent",
                "priority": "high",
                "due_at": "2030-01-01T10:00:00Z",
                "remind_at": "2030-01-01T09:00:00Z",
            },
            "idempotency_key": "autoservice-task-1",
        },
    )
    task_id = int(task["id"])
    expect(len(task["reminders"]) == 1, f"напоминание задачи: {task['reminders']}")
    expect(task["reminders"][0]["status"] == "pending", f"статус напоминания: {task['reminders']}")
    pending_before = await client.call("list_reminders", {"task_id": task_id, "status": "pending"})
    expect(pending_before["total"] == 1, f"list_reminders: {pending_before['total']}")
    extra_reminder = await client.call(
        "create_reminder",
        {
            "data": {
                "task_id": task_id,
                "remind_at": "2030-01-01T08:00:00Z",
                "recipient": "agent",
            },
            "idempotency_key": "autoservice-reminder-1",
        },
    )
    all_reminders = await client.call("list_reminders", {"task_id": task_id})
    expect(all_reminders["total"] == 2, f"напоминаний задачи: {all_reminders['total']}")
    cancelled = await client.call(
        "delete_reminder",
        {"reminder_id": int(extra_reminder["id"]), "confirm": True},
    )
    expect(cancelled.get("deleted") is True, f"отмена напоминания: {cancelled}")
    pending_after = await client.call("list_reminders", {"task_id": task_id, "status": "pending"})
    expect(pending_after["total"] == 1, f"ожидающих напоминаний: {pending_after['total']}")
    done_task = await client.call(
        "update_task",
        {"task_id": task_id, "data": {"status": "done"}, "idempotency_key": "autoservice-task-1-done"},
    )
    expect(done_task["status"] == "done", f"статус задачи: {done_task['status']}")
    pending_done = await client.call("list_reminders", {"task_id": task_id, "status": "pending"})
    expect(pending_done["total"] == 0, f"напоминания после выполнения: {pending_done['total']}")

    funnel = await client.call("report_funnel", {"pipeline_id": pipeline_id})
    by_stage = {item["name"]: item for item in funnel["stages"]}
    expected = {
        "Заявка": (0, 0),
        "Диагностика": (0, 0),
        "В работе": (0, 0),
        "Готово": (1, 1200000),
        WON_STAGE: (1, 4500000),
        LOST_STAGE: (1, 300000),
    }
    for name, (count, amount) in expected.items():
        item = by_stage.get(name)
        expect(item is not None, f"в отчёте нет стадии {name}")
        assert item is not None
        expect(
            item["deal_count"] == count and item["amount_minor"] == amount,
            f"отчёт {name}: {item['deal_count']} сделок, {item['amount_minor']} копеек",
        )
    expect(funnel["total"]["count"] == 3, f"итог сделок: {funnel['total']}")
    expect(funnel["total"]["amount_minor"] == 6000000, f"итог суммы: {funnel['total']}")

    audit_operations = [
        "draft.apply",
        "record.create",
        "record.update",
        "record.delete",
        "record.restore",
        "crm.contact.create",
        "crm.pipeline.create",
        "crm.deal.create",
        "crm.deal.stage_change",
        "crm.task.create",
    ]
    for operation in audit_operations:
        entries = await client.call(
            "get_audit_log",
            {"actor_type": "agent", "operation": operation, "limit": 20},
        )
        expect(entries["total"] >= 1, f"в аудите нет операции {operation}")
        expect(
            all(item["actor_type"] == "agent" for item in entries["items"]),
            f"в аудите {operation} есть не агент",
        )

    narrow_key = await create_scoped_key(
        "autoservice-narrow",
        ["records:read:clients", "crm:contacts:read"],
    )
    async with open_scoped_client(narrow_key) as narrow:
        allowed_records = await narrow.call("list_records", {"slug": "clients"})
        expect(allowed_records["total"] == 1, f"узкий ключ читает clients: {allowed_records}")
        allowed_contacts = await narrow.call("list_contacts", {})
        expect(allowed_contacts["total"] == 2, f"узкий ключ читает контакты: {allowed_contacts}")
        denied_records = await narrow.call_error("list_records", {"slug": "cars"})
        expect(error_code(denied_records) == "forbidden_scope", f"доступ к cars: {denied_records}")
        denied_write = await narrow.call_error(
            "create_record",
            {"slug": "clients", "data": {"name": "Запрещённый"}},
        )
        expect(error_code(denied_write) == "forbidden_scope", f"запись clients: {denied_write}")
        denied_contact_write = await narrow.call_error(
            "create_contact",
            {"data": {"first_name": "Запрещённый"}},
        )
        expect(
            error_code(denied_contact_write) == "forbidden_scope",
            f"запись контакта: {denied_contact_write}",
        )

    return {
        "client_id": client_id,
        "car_id": car_id,
        "work_order_id": work_order_id,
        "part_ids": part_ids,
        "contact_id": contact_id,
        "company_id": company_id,
        "pipeline_id": pipeline_id,
        "deal_ids": [first_deal_id, second_deal_id, third_deal_id],
        "task_id": task_id,
        "funnel_total": funnel["total"],
    }
