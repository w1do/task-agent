# MCP-инструменты

MCP-сервер агента — пакет `crm-mcp` в каталоге `mcp_server/` (версия `0.1.0`). Он не содержит бизнес-логики: инструменты работают через общий сервисный интерфейс `CrmService` (`mcp_server/crm_mcp/service/`), у которого две реализации — `http` (через `core_client.py` по `CRM_CORE_URL`) и `embedded` (прямой вызов сервисов `crm_core` в процессе с ключом агента и его scopes). Режим задаёт `CRM_MCP_MODE`, по умолчанию `http`. Схема изменяется черновиками (`create → preview → apply | reject`), записи — сервисами записей ядра.

Исходники: `mcp_server/crm_mcp/` — `tools/*.py` (инструменты), `service/` (интерфейс и реализации), `registry.py` (реестр инструментов и scopes), `availability.py` (скрытие инструментов), `mcp_doc.py` (генерация `MCP.md`), `resources.py`, `prompts.py`, `auth.py`, `config.py`, `errors.py`, `version.py`, `cli.py`, `app.py`, `core_client.py`. Документ по инструментам — [MCP.md](../MCP.md), генерируется командой `crm-mcp docs generate` из реестра.

## Запуск

Порядок старта: сначала ядро, затем MCP-сервер.

```bash
# 1. Ядро (см. docs/architecture.md)
cd backend
uv run uvicorn crm_core.main:app --reload         # http://127.0.0.1:8000

# 2. MCP-сервер (HTTP, streamable)
cd mcp_server
uv run crm-mcp serve                              # по умолчанию 127.0.0.1:8765, эндпоинт /mcp

# Вариант через stdio (для клиентов, которые запускают сервер процессом)
uv run crm-mcp serve --stdio

# Переопределение адреса
uv run crm-mcp serve --host 127.0.0.1 --port 8800

# Манифест инструментов без запуска сервера
uv run crm-mcp list-tools --json

# Документация MCP.md из реестра инструментов
uv run crm-mcp docs generate
```

Тесты: `cd mcp_server && uv run pytest`; тесты инъекций — `mcp_server/tests/test_injections.py`.

### Переменные окружения

Читаются из `.env` в корне репозитория (`mcp_server/crm_mcp/config.py`) или из окружения процесса.

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `CRM_MCP_API_KEY` | — (обязательна) | scoped-ключ агента (или legacy-ключ из env), проверяется на входящих запросах и передаётся ядру в заголовке `X-CRM-Agent-Key` |
| `CRM_CORE_URL` | `http://127.0.0.1:8000` | адрес ядра ЦРМ |
| `CRM_MCP_MODE` | `http` | режим сервисного слоя: `http` (HTTP к ядру) или `embedded` (сервисы `crm_core` в процессе) |
| `CRM_MCP_DISABLED_MODULES` | пусто | выключенные модули инструментов через запятую; их инструменты скрыты из `tools/list` и `capabilities` с причиной `module_disabled` |
| `CRM_MCP_HOST` | `127.0.0.1` | адрес, на котором слушает MCP-сервер |
| `CRM_MCP_PORT` | `8765` | порт MCP-сервера |
| `CRM_TENANT` | пусто | необязательный слаг тенанта для заголовка `X-Tenant` к ядру; пусто — тенант, к которому привязан ключ `CRM_MCP_API_KEY` |

Если `CRM_MCP_API_KEY` не задана или пуста, `crm-mcp serve` выводит сообщение `Переменная CRM_MCP_API_KEY не задана или пуста: сервер MCP не может стартовать.` и завершается с кодом `2`. Ключ не записывается в логи.

## Аутентификация

Входящие запросы к MCP-эндпоинту принимаются при одном из заголовков (`auth.py`, `AgentKeyMiddleware`):

- `X-CRM-Agent-Key: <ключ>`;
- `Authorization: Bearer <ключ>`.

Заголовок `X-CRM-Agent-Key` проверяется первым. Сравнение ключа — постоянное по времени (`hmac.compare_digest`). При отсутствии или неверном ключе сервер отвечает `401` с кодом `UNAUTHORIZED`. Эндпоинт `/health` доступен без ключа.

```bash
curl -s http://127.0.0.1:8765/mcp \
  -H "X-CRM-Agent-Key: $CRM_MCP_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
```

Ключ, которым MCP-сервер обращается к ядру, — `CRM_MCP_API_KEY`: ядро принимает его как ключ агента с ограниченными `scopes` (см. [api.md](api.md#аутентификация)). Ключ `CRM_MCP_API_KEY` становится legacy-записью `ApiKey` с явным набором прав агента и не является суперадминистратором. Перечень scopes и признаки ключа возвращает `whoami()`; вызов инструмента вне scope возвращает ошибку `forbidden_scope` с `details.required_scope`, а аудит ядра пишет `actor=agent` и `details.key_id`.

Для представлений коллекций используются scopes `views:read` и `views:write` (маршруты `/api/collections/{slug}/views`); инструменты `list_views`, `get_view`, `create_view`, `update_view`, `delete_view` находятся в `mcp_server/crm_mcp/tools/views.py`. Инструменты вне scopes ключа скрываются из `tools/list` и отклоняются при прямом вызове с `forbidden_scope`. Инструмент `capabilities` возвращает режим, версию, scopes ключа, включённые модули и списки доступных и скрытых инструментов с причинами (`missing_scope`, `module_disabled`, `config_error`). Реестр scopes и инструментов — `mcp_server/crm_mcp/registry.py`.

Ключ агента принадлежит своему тенанту (`tenant_id` в `ApiKey`), поэтому все MCP-инструменты работают в тенанте ключа; `CRM_TENANT` позволяет платформенному ключу явно выбрать тенант заголовком `X-Tenant`. Чужой тенант для обычного ключа — `403 FORBIDDEN`. `CoreClient` отклоняет сегменты пути `.`/`..` и обратные слэши в слагах до HTTP-запроса (`VALIDATION_ERROR`), поэтому параметры вроде `../drafts` не выводят инструмент на чужой маршрут ядра.

## Проверка состояния: `/health`

`GET /health` (без ключа) проверяет доступность ядра и совместимость его версии (`app.py`, `service/`; в режиме `http` — `core_client.py::probe`, в `embedded` — версия `crm_core`).

- `200` и `"status": "ok"` — ядро доступно и его версия входит в `supported_core`;
- `503` и `"status": "degraded"` — ядро недоступно или несовместимо.

Тело ответа содержит `server` (`name`, `version`, `supported_core`) и `core` (`url`, `reachable`, `version`, `compatible`, `error`, `detail`).

```bash
curl -i http://127.0.0.1:8765/health
```

## Совместимость с ядром

Версия сервера — `0.1.0`; поддерживаемый диапазон ядра — `>=0.1.0,<0.2.0` (`version.py`, `SUPPORTED_CORE`). Версия ядра читается из `GET /api/meta` (поле `core_version`).

| Код | Когда возникает |
|---|---|
| `VERSION_MISMATCH` | версия ядра вне `supported_core`; инструменты возвращают эту ошибку, `/health` — `degraded` |
| `CORE_UNAVAILABLE` | ядро не отвечает по сети; инструменты возвращают эту ошибку, `/health` — `degraded` |

При старте `crm-mcp serve` проверяет ядро и пишет в лог предупреждение (недоступно) или ошибку (несовместимо), но сервер стартует в любом случае.

## Инструменты

Всего **140 инструментов** — список получен командой `uv run crm-mcp list-tools --json`. Ниже — назначение и ключевые параметры; полные JSON-схемы и ошибки — в [MCP.md](../MCP.md) и выводе этой команды. Все списки используют курсорную пагинацию (`cursor`, `limit`, `next_cursor`), без `offset`.

Инструменты, которые меняют схему (`create_collection`, `update_collection`, `rename_collection`, `delete_collection`, `add_field`, `update_field`, `rename_field`, `remove_field`, `set_view`, `upsert_menu_item`, `delete_menu_item`, `rollback_collection`, `create_draft`, `generate_schema_from_text`), возвращают черновик, а не применяют изменение. Применяются они через `apply_draft`.

### Возможности ключа (`tools/capabilities.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `capabilities` | режим, версия, scopes ключа, включённые модули, доступные и скрытые инструменты с причинами | — |

### Коллекции и поля (`tools/collections.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_collections` | список коллекций: slug, название, версия схемы, поля | `cursor`, `limit` |
| `get_collection_schema` | полная схема коллекции | `slug` |
| `create_collection` | черновик создания коллекции с полями | `slug`, `name`, `fields` (список `FieldInput`: `key`, `label`, `type`, `required`, `config`, `order`), `description`, `icon`, `view`, `idempotency_key`, `note` |
| `update_collection` | черновик изменения названия, описания, иконки, представления или слага (`new_slug` → `rename_collection`) | `slug`, `name`, `description`, `icon`, `view`, `new_slug` |
| `rename_collection` | черновик переименования коллекции: `slug` меняется, меню и права переходят, значения записей сохраняются | `slug`, `new_slug`, `idempotency_key`, `note` |
| `delete_collection` | черновик удаления коллекции (деструктивный) | `slug`, `idempotency_key`, `note` |
| `add_field` | черновик добавления поля | `slug`, поля `FieldInput` |
| `update_field` | черновик изменения поля (`label`, `type`, `required`, `config`, `order`); `new_key` порождает `rename_field`; смена типа деструктивна, значения мигрирует обработчик модуля | `slug`, `key`, `new_key`, изменяемые атрибуты |
| `rename_field` | черновик переименования ключа поля; значения записей переносятся, подтверждение не требуется | `slug`, `key`, `new_key`, `idempotency_key`, `note` |
| `remove_field` | черновик удаления поля; при применении ключ удаляется из записей, снапшот и подтверждение обязательны | `slug`, `key` |

### Записи (`tools/records.py`)

Записи не проходят через черновик: создание, изменение и удаление выполняются сразу, значения валидируются модулями полей. Удаление мягкое (`deleted_at`), записи видны в `list_trash` и восстанавливаются `restore_record`; `delete_record` и окончательное удаление `purge_record` требуют `confirm=true`. `create_record`, `update_record` и bulk-операции принимают `idempotency_key`: повтор с тем же ключом и аргументами возвращает первый результат, с другими аргументами — `IDEMPOTENCY_CONFLICT`; ключи хранит ядро в таблице `idempotency_keys` (миграция `0013_idempotency`), REST принимает заголовок `Idempotency-Key`. Bulk-операции ограничены `bulk_max_records` в `Settings` и работают в режиме `atomic` (всё или ничего) или `partial` (построчный отчёт). История правок — `record_versions` и `rollback_record_version`; `expand` раскрывает связи `ref`/`ref_many` и возвращает вычисленные `lookup`/`rollup`.

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_records` | записи с фильтрами, полнотекстовым поиском, сортировкой, курсорной пагинацией и раскрытием связей | `slug`, `filters` (строки `key:op:value`, `op` = `eq`/`ne`/`contains`/`gt`/`gte`/`lt`/`lte`), `q`, `sort` (ключи через запятую, `-` — по убыванию), `cursor` (`next_cursor` из предыдущего ответа), `limit` (1–200, по умолчанию 50), `expand` (список полей связей); ответ содержит `next_cursor` |
| `get_record` | одна запись, при необходимости с раскрытыми связями | `slug`, `record_id`, `expand` |
| `create_record` | создать запись; `idempotency_key` защищает от дублей | `slug`, `data`, `idempotency_key` |
| `update_record` | частично обновить запись; `idempotency_key` защищает от повторного изменения | `slug`, `record_id`, `data`, `idempotency_key` |
| `delete_record` | мягко удалить запись (в корзину); требуется `confirm=true`, иначе `CONFIRMATION_REQUIRED` | `slug`, `record_id`, `confirm` |
| `bulk_create_records` | создать несколько записей; лимит из `bulk_max_records`, режим `atomic` или `partial` | `slug`, `records`, `mode`, `idempotency_key` |
| `bulk_update_records` | обновить несколько записей (`items` или `records`: `{id, data}`) в режиме `atomic` или `partial` | `slug`, `items`/`records`, `mode`, `idempotency_key` |
| `bulk_delete_records` | удалить несколько записей (`record_ids` или `ids`) в режиме `atomic` или `partial` | `slug`, `record_ids`/`ids`, `mode`, `idempotency_key` |
| `list_trash` | записи корзины с фильтрами, поиском, сортировкой и пагинацией | `slug`, `filters`, `q`, `sort`, `cursor`, `limit`, `expand` |
| `restore_record` | восстановить запись из корзины с проверкой `unique` и ref-целей | `slug`, `record_id` |
| `purge_record` | окончательно удалить запись из корзины; без `confirm=true` → `CONFIRMATION_REQUIRED` | `slug`, `record_id`, `confirm` |
| `record_versions` | история версий записи (до/после, автор, операция) | `slug`, `record_id`, `cursor`, `limit` |
| `rollback_record_version` | откатить запись к версии с подтверждением и проверкой текущей схемой | `slug`, `record_id`, `version`, `confirm` |
| `search_records` | поиск одним запросом по одной или всем коллекциям с учётом прав, tenant и row-level; ответ содержит `items`, `collections`, `total`, `limit`, `next_cursor` | `query`, `collections` (слаги; по умолчанию все), `cursor`, `limit` (1–200, по умолчанию 20) |
| `aggregate_records` | агрегации `count`/`sum`/`avg`/`min`/`max` с фильтрами, поиском и группировкой; `bucket` — `day`/`month` для date-полей | `slug`, `metrics` (список `count`, `count:поле`, `sum:поле`, `avg:поле`, `min:поле`, `max:поле`), `group_by`, `bucket`, `filters`, `q` |

### Доменные сущности (`tools/contacts.py`, `tools/pipelines.py`, `tools/deals.py`, `tools/tasks.py`, `tools/timeline.py`, `tools/jobs.py`)

Доменные пакеты подключаются модулями `crm_contacts`, `crm_pipelines`, `crm_deals`, `crm_tasks`, `crm_timeline`, `task_queue` (см. [crm-domain.md](crm-domain.md)). Их инструменты требуют доменных scopes `crm:<раздел>:read|write`; удаления требуют `confirm=true`, а создания и обновления принимают `idempotency_key`.

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_contacts` | контакты с поиском, фильтрами и курсором | `q`, `company_id`, `owner`, `tag`, `trash`, `cursor`, `limit` |
| `get_contact` | контакт по идентификатору | `contact_id` |
| `create_contact` | создать контакт | `data`, `idempotency_key` |
| `update_contact` | частично обновить контакт | `contact_id`, `data`, `idempotency_key` |
| `delete_contact` | мягко удалить контакт | `contact_id`, `confirm` |
| `restore_contact` | восстановить контакт из корзины | `contact_id` |
| `list_companies`, `get_company`, `create_company`, `update_company`, `delete_company`, `restore_company` | компании: список, чтение, создание, обновление, удаление и восстановление | аналогично контактам (`company_id`) |
| `list_pipelines`, `get_pipeline`, `create_pipeline`, `update_pipeline`, `delete_pipeline` | воронки со стадиями и правилами переходов | `pipeline_id`, `data`, `confirm`, `idempotency_key` |
| `create_pipeline_stage`, `update_pipeline_stage`, `delete_pipeline_stage` | стадии воронки: порядок, тип `open|won|lost`, вероятность, обязательные поля | `pipeline_id`, `stage_id`, `data`, `confirm`, `idempotency_key` |
| `list_deals`, `get_deal`, `create_deal`, `update_deal`, `delete_deal`, `restore_deal` | сделки: суммы в минорных единицах, валюта, связи, теги, custom fields, мягкое удаление | `deal_id`, `data`, `q`, фильтры воронки/стадии/контакта/компании/владельца/статуса/тега, `trash`, `cursor`, `limit`, `confirm`, `idempotency_key` |
| `change_deal_stage` | переход сделки по стейт-машине; для `lost` нужен `lost_reason` | `deal_id`, `stage_id`, `lost_reason`, `idempotency_key` |
| `deal_stage_history` | история стадий и время в стадии | `deal_id`, `cursor`, `limit` |
| `aggregate_deals` | количество и сумма сделок по статусам | `pipeline_id`, `stage_id`, `owner`, `status` |
| `list_tasks`, `get_task`, `create_task`, `update_task`, `delete_task`, `restore_task` | задачи: исполнитель, срок, приоритет, статус, связи, выборки `all|mine|overdue|today` | `task_id`, `data`, `view`, фильтры, `trash`, `cursor`, `limit`, `confirm`, `idempotency_key` |
| `list_reminders`, `create_reminder`, `delete_reminder` | напоминания задач (`in_app`), создание ставит фоновую задачу | `task_id`, `status`, `data`, `reminder_id`, `confirm`, `idempotency_key` |
| `list_timeline` | лента активностей сущности по курсору | `entity_type`, `entity_id`, `cursor`, `limit` |
| `add_activity` | добавить звонок, письмо, встречу или заметку | `entity_type`, `entity_id`, `data`, `idempotency_key` |
| `list_comments`, `add_comment` | комментарии и упоминания `@user` с уведомлениями | `entity_type`, `entity_id`, `data`, `cursor`, `limit`, `idempotency_key` |
| `list_notifications`, `mark_notification_read` | уведомления получателя и отметка о прочтении | `recipient`, `unread`, `notification_id`, `cursor`, `limit`, `idempotency_key` |
| `list_jobs`, `retry_job` | статистика очереди, dead-letter и повтор задачи | `status`, `kind`, `job_id`, `cursor`, `limit`, `idempotency_key` |

### Фоновые миграции (`tools/migrations.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_migrations` | задачи фоновой миграции записей: статус, прогресс, ошибка | `status` (`pending`/`running`/`completed`/`failed`), `collection`, `cursor`, `limit` (1–200, по умолчанию 50) |

### Представления и навигация (`tools/views.py`, `tools/navigation.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `set_view` | черновик замены описания представления коллекции | `slug`, `view` (например, `{"kind": "table"}`) |
| `list_views` | представления коллекции: свои и общие, курсорная пагинация | `slug`, `cursor`, `limit` |
| `get_view` | представление коллекции по идентификатору | `slug`, `view_id` |
| `create_view` | создать представление (`table`, `kanban`, `calendar`, `cards`) | `slug`, `name`, `kind`, `config`, `shared`, `is_default` |
| `update_view` | изменить представление | `slug`, `view_id`, `name`, `kind`, `config`, `shared`, `is_default` |
| `delete_view` | удалить представление | `slug`, `view_id` |
| `get_navigation` | меню, разделы и хлебные крошки из метаданных | — |
| `upsert_menu_item` | черновик создания или обновления пункта левого меню с привязкой к коллекции | `label`, `collection`, `icon`, `order`, `parent`, `menu_item_id` |
| `delete_menu_item` | черновик удаления пункта меню вместе с дочерними | `label` или `menu_item_id` |

### Модули полей (`tools/modules.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_modules` | реестр модулей: активные, отклонённые, версии | — |
| `rescan_modules` | пересканировать каталог `field_modules/`; новые/изменённые модули получают `untrusted_changed` | `confirm` (по умолчанию `false`, без него `CONFIRMATION_REQUIRED`) |
| `register_module` | зарегистрировать модуль по имени каталога и вернуть статус | `name`, `confirm` (по умолчанию `false`) |
| `trust_module` | подтвердить доверие модулю по текущим хэшам `module.py`/`manifest.json` | `name`, `confirm` (по умолчанию `false`) |

### Пользователи и права (`tools/users.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_users` | пользователи и их права на разделы | `cursor`, `limit` |
| `create_user` | создать пользователя; по умолчанию без прав на разделы | `email`, `password`, `display_name`, `is_superadmin` |
| `grant_access` | выдать доступ к разделу | `collection`, `user_id` или `email`, `can_read`, `can_write` |
| `revoke_access` | отозвать доступ к разделу | `collection`, `user_id` или `email` |

`grant_access` и `revoke_access` принимают `email` и сами находят пользователя через `GET /api/users`; если пользователя нет — `NOT_FOUND`.

### Черновики (`tools/drafts.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `create_draft` | создать черновик из операций или raw JSON, вернуть превью | ровно одно из `operations` / `raw`; `base_version`, `idempotency_key`, `note` |
| `list_drafts` | черновики, новые сверху | `status` (`pending`, `invalid`, `applied`, `rejected`), `cursor`, `limit` |
| `get_draft` | черновик: операции, ошибки, статус, результат | `draft_id` |
| `preview_draft` | превью: классификация, diff, предупреждения, ошибки, будущая схема | `draft_id` |
| `edit_draft` | заменить операции или raw JSON и пересчитать превью | `draft_id`, `operations` или `raw`, `note` |
| `apply_draft` | применить черновик; перед деструктивными операциями снимает снапшот данных | `draft_id`, `confirm_destructive` (по умолчанию `false`) |
| `reject_draft` | отклонить черновик, данные не меняются | `draft_id`, `reason` |
| `generate_schema_from_text` | сгенерировать черновик коллекции по текстовому запросу | `prompt`, `idempotency_key` |

`edit_draft` без `operations`, `raw` и `note` возвращает `VALIDATION_ERROR`.

### Аудит, настройки, версии (`tools/audit.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `get_audit_log` | журнал аудита (только чтение) | `actor_type` (`agent`/`user`), `actor_id`, `operation`, `result` (`success`/`failure`), `target`, `since`, `until`, `cursor`, `limit` |
| `get_settings` | настройки ядра, включая авторежим | — |
| `set_auto_mode` | включить или выключить авторежим | `enabled` |
| `list_versions` | версии схемы коллекции для истории и отката | `slug`, `cursor`, `limit` |
| `rollback_collection` | черновик отката коллекции к версии; при применении схема и значения полей восстанавливаются из снапшота данных версии (без снапшота — предупреждение `ROLLBACK_DATA_MISSING`) | `slug`, `version` |

### Резервные копии (`tools/backups.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `backup_create` | создать резервную копию базы и вернуть её метаданные | — |
| `backup_list` | список резервных копий, новые сверху | `cursor`, `limit` |
| `backup_verify` | восстановить копию во временную базу и сверить счётчики таблиц и миграции | `backup_id` |
| `backup_restore` | восстановить базу из резервной копии | `backup_id`, `confirm` (обязателен `true`; без него `CONFIRMATION_REQUIRED`) |

Инструменты требуют прав супер-администратора ядра; `backup_create` и `backup_restore` пишут запись в журнал аудита.

### Навигация по проекту (`tools/project.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `whoami` | тип актора, `key_id`, `scopes` и `legacy_key` ключа агента или пользователя | — |
| `describe_project` | версия ядра, коллекции, модули, настройки и правила изменений | — |
| `search_docs` | поиск по строкам `AGENTS.md` и `docs/*.md` и по каталогу ядра | `query`, `limit` (1–100, по умолчанию 20) |
| `get_catalog` | автокаталог коллекций, полей и модулей | `markdown` (`false` — JSON, `true` — Markdown) |

`search_docs` читает файлы репозитория; если `docs/` отсутствует, возвращает совпадения только из `AGENTS.md` и каталога, без ошибки. При недоступности каталога ядра поле `catalog_error` содержит код ошибки.

### Совместимость skill-пакета (`tools/skill.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `check_skill_compatibility` | проверить совместимость skill-пакета с этим сервером MCP и ядром | `skill_version`, `core_version` — значения из `manifest.json` пакета |

Совместимо, если совпадает major-версия (при major `0` — ещё и minor): `skill_version` сравнивается с версией сервера, `core_version` — с версией ядра; ядро должно попадать в поддерживаемый диапазон. Несовместимость возвращает ошибку `SKILL_VERSION_MISMATCH` с деталями `{skill, server, core}`; недоступное ядро — `CORE_UNAVAILABLE`. Правила сборки, установки и проверки — в [skill-package.md](skill-package.md).

## Формат ответа на изменения

Инструменты, которые создают или применяют черновик, возвращают один и тот же объект (`tools/common.py::describe_draft`):

```json
{
  "applied": false,
  "draft": { "id": 12, "status": "pending", "...": "..." },
  "preview": { "classification": "additive", "diff": [], "warnings": [], "errors": [] },
  "result": null,
  "message": "Черновик подготовлен (аддитивные изменения). Проверьте превью и примените.",
  "next_steps": [
    "preview_draft(draft_id=12)",
    "apply_draft(draft_id=12)",
    "reject_draft(draft_id=12)"
  ]
}
```

- `applied` — `true`, если ядро применило черновик сразу (авторежим и аддитивное изменение); тогда `result` содержит итог, `preview` — `null`.
- `draft` — объект черновика из ядра.
- `preview` — превью; для `invalid` — с ошибками.
- `classification` — `additive`, `destructive` или `invalid`.
- `message` — подсказка для агента на языке ответа.
- `next_steps` — готовые вызовы инструментов. Для `destructive` следующий шаг — `apply_draft(draft_id=…, confirm_destructive=true)`; для `invalid` предлагаются `edit_draft` и `reject_draft`.

`apply_draft` возвращает `{"applied": true, "draft": …, "result": …, "message": …}` без `preview` и `next_steps`.

## Ошибки

Ошибки ядра передаются агенту как ошибки инструмента с тем же envelope, что и в HTTP API (`errors.py`, `raise_core_error`):

```json
{"error": {"code": "DRAFT_STATE_CONFLICT", "message": "…", "details": {}, "trace_id": "…"}}
```

Коды ядра — в [api.md](api.md) и [collections.md](collections.md). Собственные коды MCP-сервера:

| Код | Значение |
|---|---|
| `CORE_UNAVAILABLE` | ядро недоступно |
| `CORE_ERROR` | ядро вернуло ответ, не сопоставленный ошибке (например, не JSON или HTTP-ошибка без envelope) |
| `VERSION_MISMATCH` | версия ядра вне `supported_core` |
| `UNAUTHORIZED` | ключ агента не принят (HTTP `401`, на уровне транспорта) |
| `forbidden_scope` | вызов вне scopes ключа агента; `details.required_scope` — требуемый scope |
| `CONFIRMATION_REQUIRED` | деструктивная операция (`delete_record`, `purge_record`, `rollback_record_version`, `apply_draft`, `backup_restore`, `rescan_modules`, `register_module`, `trust_module`, `delete_contact`/`delete_company`/`delete_deal`/`delete_pipeline`/`delete_pipeline_stage`/`delete_task`/`delete_reminder`, `delete_attachment`, `delete_webhook`, `delete_automation`, `merge_duplicates`) без `confirm=true`/`confirm_destructive=true` |
| `WEBHOOK_URL_BLOCKED` | адрес вебхука запрещён (схема, приватный/loopback диапазон после DNS, учётные данные) |
| `ATTACHMENT_TYPE_NOT_ALLOWED`, `ATTACHMENT_CONTENT_MISMATCH`, `INVALID_ATTACHMENT_LINK` | нарушения при загрузке/скачивании вложений |
| `IDEMPOTENCY_CONFLICT` | `idempotency_key` уже использован с другими аргументами |
| `MODULE_DISABLED` | инструмент скрыт через `CRM_MCP_DISABLED_MODULES` |
| `CONFIG_ERROR` | инструмент отсутствует в реестре или не зарегистрирован |

В режиме `embedded` доменные ошибки `crm_core` преобразуются в тот же конверт `{error: {code, message, details, trace_id}}`; `FORBIDDEN_SCOPE` передаётся как `forbidden_scope`.

## Ресурсы

Ресурсы читаются через MCP `resources/read` (`resources.py`).

| URI | Тип | Содержимое |
|---|---|---|
| `crm://data-model` | `text/markdown` | модель данных: коллекции, поля, записи, черновики, конвейер изменений |
| `crm://modules` | `application/json` | реестр модулей полей из `GET /api/modules` |
| `crm://safe-changes` | `text/markdown` | правила безопасных изменений: аддитивные и деструктивные, подтверждение, версии, идемпотентность |
| `crm://catalog` | `text/markdown` | автокаталог ядра (`GET /api/catalog.md`) |
| `crm://collections/{slug}` | `application/json` | схема коллекции по slug (`GET /api/collections/{slug}`) |

## Промпты

Промпты (`prompts.py`) — готовые инструкции для агента:

- `build_crm_section(goal)` — сборка раздела: ориентировка (`describe_project`, `list_modules`) → черновик (`generate_schema_from_text` или `create_draft`, в том числе `upsert_menu_item` для пункта меню) → `preview_draft` → `apply_draft` → проверка через `get_collection_schema` и `get_navigation`;
- `safe_schema_change(change)` — изменение схемы с классификацией, подтверждением деструктивных операций, версиями и откатом.

## Типовой сценарий агента

Создание раздела из текстового описания:

1. `generate_schema_from_text(prompt="Клиенты: имя, телефон, статус")` — ядро возвращает черновик и превью.
2. `preview_draft(draft_id=…)` — проверить `classification`, `diff`, `warnings`, `errors`. При ошибках — `edit_draft(draft_id=…, operations=[…])`.
3. `apply_draft(draft_id=…)` — для деструктивных изменений добавить `confirm_destructive=true` после согласия пользователя.
4. `get_navigation()` — убедиться, что раздел появился в меню.
5. `create_record(slug="clients", data={…})` — добавить запись.

Проверка по сценарию — `mcp_server/tests/test_agent_scenario.py`.

## Связанные документы

- [api.md](api.md) — HTTP API ядра и аутентификация;
- [collections.md](collections.md) — черновики, подтверждение и коды ошибок;
- [field-modules.md](field-modules.md) — модули полей;
- [architecture.md](architecture.md) — запуск ядра и переменные окружения.
