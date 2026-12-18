from __future__ import annotations

from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

from crm_core.modules_registry import (
    JobHandlerSpec,
    McpToolSpec,
    MigrationSpec,
    ModuleSpec,
)

if TYPE_CHECKING:
    from crm_core.context import AppContext


def _tool(name: str, scope: str, description: str) -> McpToolSpec:
    return McpToolSpec(name=name, scope=scope, description=description)


def _migration(revision: str) -> MigrationSpec:
    return MigrationSpec(
        path=f"backend/alembic/versions/{revision}.py",
        revisions=(revision,),
    )


def _queue_worker_task(ctx: AppContext) -> Coroutine[Any, Any, None] | None:
    if not ctx.settings.task_queue_worker_enabled:
        return None
    from crm_domain.task_queue import service as queue_service

    return queue_service.run_worker(ctx)


def _contacts_module() -> ModuleSpec:
    from crm_domain.contacts import api as contacts_api

    return ModuleSpec(
        name="crm_contacts",
        title="Контакты и компании",
        routers=(contacts_api.router,),
        mcp_tool_specs=(
            _tool(
                "list_contacts",
                "crm:contacts:read",
                "Контакты с поиском, фильтрами и курсорной пагинацией",
            ),
            _tool("get_contact", "crm:contacts:read", "Контакт по идентификатору"),
            _tool("create_contact", "crm:contacts:write", "Создать контакт"),
            _tool("update_contact", "crm:contacts:write", "Обновить контакт"),
            _tool("delete_contact", "crm:contacts:write", "Мягко удалить контакт"),
            _tool("restore_contact", "crm:contacts:write", "Восстановить контакт из корзины"),
            _tool(
                "list_companies",
                "crm:companies:read",
                "Компании с поиском, фильтрами и курсорной пагинацией",
            ),
            _tool("get_company", "crm:companies:read", "Компания по идентификатору"),
            _tool("create_company", "crm:companies:write", "Создать компанию"),
            _tool("update_company", "crm:companies:write", "Обновить компанию"),
            _tool("delete_company", "crm:companies:write", "Мягко удалить компанию"),
            _tool("restore_company", "crm:companies:write", "Восстановить компанию из корзины"),
        ),
        migrations=(_migration("0014_crm_contacts"),),
        permissions=(
            "crm.contacts.read",
            "crm.contacts.write",
            "crm.companies.read",
            "crm.companies.write",
        ),
        scopes=(
            "crm:contacts:read",
            "crm:contacts:write",
            "crm:companies:read",
            "crm:companies:write",
        ),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _pipelines_module() -> ModuleSpec:
    from crm_domain.pipelines import api as pipelines_api
    from crm_domain.pipelines import service as pipelines_service

    return ModuleSpec(
        name="crm_pipelines",
        title="Воронки и стадии",
        routers=(pipelines_api.router,),
        mcp_tool_specs=(
            _tool("list_pipelines", "crm:pipelines:read", "Воронки со стадиями и переходами"),
            _tool("get_pipeline", "crm:pipelines:read", "Воронка по идентификатору"),
            _tool("create_pipeline", "crm:pipelines:write", "Создать воронку со стадиями"),
            _tool("update_pipeline", "crm:pipelines:write", "Изменить воронку и правила переходов"),
            _tool("delete_pipeline", "crm:pipelines:write", "Мягко удалить воронку"),
            _tool("create_pipeline_stage", "crm:pipelines:write", "Добавить стадию воронки"),
            _tool("update_pipeline_stage", "crm:pipelines:write", "Изменить стадию воронки"),
            _tool("delete_pipeline_stage", "crm:pipelines:write", "Удалить стадию воронки"),
        ),
        migrations=(_migration("0015_crm_pipelines"),),
        startup_tasks=(pipelines_service.ensure_default_pipeline_startup,),
        permissions=("crm.pipelines.read", "crm.pipelines.write"),
        scopes=("crm:pipelines:read", "crm:pipelines:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _deals_module() -> ModuleSpec:
    from crm_domain.deals import api as deals_api

    return ModuleSpec(
        name="crm_deals",
        title="Сделки",
        routers=(deals_api.router,),
        mcp_tool_specs=(
            _tool("list_deals", "crm:deals:read", "Сделки с поиском, фильтрами и курсорной пагинацией"),
            _tool("get_deal", "crm:deals:read", "Сделка по идентификатору"),
            _tool("create_deal", "crm:deals:write", "Создать сделку"),
            _tool("update_deal", "crm:deals:write", "Обновить сделку"),
            _tool("delete_deal", "crm:deals:write", "Мягко удалить сделку"),
            _tool("restore_deal", "crm:deals:write", "Восстановить сделку из корзины"),
            _tool("change_deal_stage", "crm:deals:write", "Перевести сделку на другую стадию"),
            _tool("deal_stage_history", "crm:deals:read", "История стадий сделки со временем в стадии"),
            _tool("aggregate_deals", "crm:deals:read", "Сводка сделок по статусам и суммам"),
        ),
        migrations=(_migration("0016_crm_deals"),),
        permissions=("crm.deals.read", "crm.deals.write"),
        scopes=("crm:deals:read", "crm:deals:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _tasks_module() -> ModuleSpec:
    from crm_domain.tasks import api as tasks_api
    from crm_domain.tasks import service as tasks_service

    return ModuleSpec(
        name="crm_tasks",
        title="Задачи и напоминания",
        routers=(tasks_api.router,),
        mcp_tool_specs=(
            _tool("list_tasks", "crm:tasks:read", "Задачи с выборками мои, просроченные, на сегодня"),
            _tool("get_task", "crm:tasks:read", "Задача по идентификатору"),
            _tool("create_task", "crm:tasks:write", "Создать задачу и напоминание"),
            _tool("update_task", "crm:tasks:write", "Обновить задачу и её напоминания"),
            _tool("delete_task", "crm:tasks:write", "Мягко удалить задачу"),
            _tool("restore_task", "crm:tasks:write", "Восстановить задачу из корзины"),
            _tool("list_reminders", "crm:tasks:read", "Напоминания задач"),
            _tool("create_reminder", "crm:tasks:write", "Создать напоминание задачи"),
            _tool("delete_reminder", "crm:tasks:write", "Отменить напоминание задачи"),
        ),
        migrations=(_migration("0017_crm_tasks"),),
        job_handlers=(
            JobHandlerSpec(
                kind=tasks_service.REMINDER_JOB_KIND,
                handler=tasks_service.handle_task_reminder,
            ),
        ),
        permissions=("crm.tasks.read", "crm.tasks.write"),
        scopes=("crm:tasks:read", "crm:tasks:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _timeline_module() -> ModuleSpec:
    from crm_domain.timeline import api as timeline_api

    return ModuleSpec(
        name="crm_timeline",
        title="Таймлайн активностей и комментарии",
        routers=(timeline_api.router,),
        mcp_tool_specs=(
            _tool("list_timeline", "crm:timeline:read", "Лента активностей сущности с курсором"),
            _tool("add_activity", "crm:timeline:write", "Добавить звонок, письмо, встречу или заметку"),
            _tool("list_comments", "crm:timeline:read", "Комментарии сущности с упоминаниями"),
            _tool("add_comment", "crm:timeline:write", "Добавить комментарий с упоминаниями и уведомлениями"),
            _tool("list_notifications", "crm:timeline:read", "Уведомления пользователя"),
            _tool("mark_notification_read", "crm:timeline:write", "Отметить уведомление прочитанным"),
        ),
        migrations=(_migration("0018_crm_timeline"),),
        permissions=("crm.timeline.read", "crm.timeline.write"),
        scopes=("crm:timeline:read", "crm:timeline:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _task_queue_module() -> ModuleSpec:
    from crm_domain.task_queue import api as queue_api

    return ModuleSpec(
        name="task_queue",
        title="Фоновая очередь задач",
        routers=(queue_api.router,),
        mcp_tool_specs=(
            _tool("list_jobs", "crm:jobs:read", "Статистика очереди, задачи и dead-letter"),
            _tool("retry_job", "crm:jobs:write", "Повторить задачу из dead-letter"),
        ),
        migrations=(_migration("0019_task_queue"),),
        background_tasks=(_queue_worker_task,),
        permissions=("crm.jobs.read", "crm.jobs.write"),
        scopes=("crm:jobs:read", "crm:jobs:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _attachments_module() -> ModuleSpec:
    from crm_domain.attachments import api as attachments_api

    return ModuleSpec(
        name="crm_attachments",
        title="Вложения",
        routers=(attachments_api.router,),
        mcp_tool_specs=(
            _tool("upload_attachment", "crm:attachments:write", "Загрузить вложение к сущности (base64)"),
            _tool("list_attachments", "crm:attachments:read", "Вложения сущности"),
            _tool("delete_attachment", "crm:attachments:write", "Удалить вложение"),
            _tool(
                "create_attachment_download_link",
                "crm:attachments:read",
                "Подписанная ссылка на скачивание вложения с TTL",
            ),
        ),
        migrations=(_migration("0020_crm_attachments"),),
        permissions=("crm.attachments.read", "crm.attachments.write"),
        scopes=("crm:attachments:read", "crm:attachments:write"),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def _import_export_module() -> ModuleSpec:
    from crm_domain.import_export import api as import_export_api
    from crm_domain.import_export import service as import_export_service

    return ModuleSpec(
        name="crm_import_export",
        title="Импорт и экспорт CSV/XLSX",
        routers=(import_export_api.router,),
        mcp_tool_specs=(
            _tool("import_start", "crm:imports:write", "Запустить импорт CSV/XLSX с маппингом"),
            _tool("import_status", "crm:imports:read", "Статус и отчёт задачи импорта"),
            _tool("export", "crm:imports:read", "Экспорт выборки в CSV или XLSX"),
        ),
        migrations=(_migration("0021_crm_import_export"),),
        job_handlers=(
            JobHandlerSpec(
                kind=import_export_service.IMPORT_JOB_KIND,
                handler=import_export_service.handle_import_job,
            ),
        ),
        permissions=("crm.imports.read", "crm.imports.write"),
        scopes=("crm:imports:read", "crm:imports:write"),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def _dedup_module() -> ModuleSpec:
    from crm_domain.dedup import api as dedup_api

    return ModuleSpec(
        name="crm_dedup",
        title="Дубли и слияние записей",
        routers=(dedup_api.router,),
        mcp_tool_specs=(
            _tool("find_duplicates", "crm:dedup:read", "Поиск дублей контактов и компаний"),
            _tool("merge_duplicates", "crm:dedup:write", "Слияние дубля с переносом связей"),
            _tool("list_merges", "crm:dedup:read", "История слияний"),
        ),
        migrations=(_migration("0022_crm_dedup"),),
        permissions=("crm.dedup.read", "crm.dedup.write"),
        scopes=("crm:dedup:read", "crm:dedup:write"),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def _webhooks_module() -> ModuleSpec:
    from crm_domain.webhooks import api as webhooks_api
    from crm_domain.webhooks import service as webhooks_service

    return ModuleSpec(
        name="crm_webhooks",
        title="Вебхуки и события outbox",
        routers=(webhooks_api.router,),
        mcp_tool_specs=(
            _tool("list_webhooks", "crm:webhooks:read", "Подписки на вебхуки"),
            _tool("get_webhook", "crm:webhooks:read", "Подписка на вебхук"),
            _tool("create_webhook", "crm:webhooks:write", "Создать подписку на вебхук"),
            _tool("update_webhook", "crm:webhooks:write", "Изменить подписку на вебхук"),
            _tool("delete_webhook", "crm:webhooks:write", "Удалить подписку на вебхук"),
            _tool(
                "list_webhook_deliveries",
                "crm:webhooks:read",
                "Журнал доставок вебхуков",
            ),
            _tool(
                "retry_webhook_delivery",
                "crm:webhooks:write",
                "Повторить доставку вебхука",
            ),
        ),
        migrations=(_migration("0023_crm_webhooks"),),
        job_handlers=(
            JobHandlerSpec(
                kind=webhooks_service.DELIVERY_JOB_KIND,
                handler=webhooks_service.deliver_webhook,
            ),
        ),
        permissions=("crm.webhooks.read", "crm.webhooks.write"),
        scopes=("crm:webhooks:read", "crm:webhooks:write"),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def _automations_module() -> ModuleSpec:
    from crm_domain.automations import api as automations_api
    from crm_domain.automations import service as automations_service

    return ModuleSpec(
        name="crm_automations",
        title="Автоматизации и уведомления",
        routers=(automations_api.router, automations_api.notifications_router),
        mcp_tool_specs=(
            _tool("list_automations", "crm:automations:read", "Правила автоматизаций"),
            _tool("get_automation", "crm:automations:read", "Правило автоматизации"),
            _tool("create_automation", "crm:automations:write", "Создать правило автоматизации"),
            _tool("update_automation", "crm:automations:write", "Изменить правило автоматизации"),
            _tool("delete_automation", "crm:automations:write", "Удалить правило автоматизации"),
            _tool(
                "list_automation_runs",
                "crm:automations:read",
                "Журнал запусков автоматизаций",
            ),
        ),
        migrations=(_migration("0024_crm_automations"),),
        job_handlers=(
            JobHandlerSpec(
                kind=automations_service.AUTOMATION_JOB_KIND,
                handler=automations_service.run_automation_job,
            ),
        ),
        permissions=("crm.automations.read", "crm.automations.write"),
        scopes=("crm:automations:read", "crm:automations:write"),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def _reports_module() -> ModuleSpec:
    from crm_domain.reports import api as reports_api

    return ModuleSpec(
        name="crm_reports",
        title="Отчёты и дашборды",
        routers=(reports_api.router,),
        mcp_tool_specs=(
            _tool("report_funnel", "crm:reports:read", "Воронка: стадии, конверсия, время в стадии"),
            _tool("report_conversion", "crm:reports:read", "Конверсия по периодам"),
            _tool("report_revenue", "crm:reports:read", "Выручка по периодам и валютам"),
            _tool("report_managers", "crm:reports:read", "Отчёт по менеджерам"),
            _tool("report_overdue_tasks", "crm:reports:read", "Просроченные задачи"),
        ),
        permissions=("crm.reports.read",),
        scopes=("crm:reports:read",),
        locales=("ru", "en"),
        dependencies=("core", "auth"),
    )


def build_domain_modules() -> tuple[ModuleSpec, ...]:
    return (
        _contacts_module(),
        _pipelines_module(),
        _deals_module(),
        _task_queue_module(),
        _tasks_module(),
        _timeline_module(),
        _attachments_module(),
        _import_export_module(),
        _dedup_module(),
        _webhooks_module(),
        _automations_module(),
        _reports_module(),
    )
