# Доменный слой CRM

Доменный слой вынесен в пакет `backend/crm_domain/` и зависит от ядра `crm_core`, а не наоборот. Пакеты регистрируются в реестре модулей приложения как `ModuleSpec` (`backend/crm_domain/domain_modules.py`) и включаются через `CRM_ENABLED_MODULES`/`enabled_modules`. Выключенный модуль не подключает свои роутеры и не запускает фоновые задачи; `GET /api/meta` возвращает его инструменты, миграции, scopes и права.

## Модули

| Модуль | Назначение | Роутеры | MCP-инструменты | Миграция |
|---|---|---|---|---|
| `crm_contacts` | контакты и компании | `/api/crm/contacts`, `/api/crm/companies` | `list_contacts`, `get_contact`, `create_contact`, `update_contact`, `delete_contact`, `restore_contact`, `list_companies`, `get_company`, `create_company`, `update_company`, `delete_company`, `restore_company` | `0014_crm_contacts` |
| `crm_pipelines` | воронки, стадии, стейт-машина | `/api/crm/pipelines` | `list_pipelines`, `get_pipeline`, `create_pipeline`, `update_pipeline`, `delete_pipeline`, `create_pipeline_stage`, `update_pipeline_stage`, `delete_pipeline_stage` | `0015_crm_pipelines` |
| `crm_deals` | сделки, история стадий, агрегаты | `/api/crm/deals` | `list_deals`, `get_deal`, `create_deal`, `update_deal`, `delete_deal`, `restore_deal`, `change_deal_stage`, `deal_stage_history`, `aggregate_deals` | `0016_crm_deals` |
| `task_queue` | фоновая очередь задач | `/api/jobs` | `list_jobs`, `retry_job` | `0019_task_queue` |
| `crm_tasks` | задачи и напоминания | `/api/crm/tasks`, `/api/crm/reminders` | `list_tasks`, `get_task`, `create_task`, `update_task`, `delete_task`, `restore_task`, `list_reminders`, `create_reminder`, `delete_reminder` | `0017_crm_tasks` |
| `crm_timeline` | активности, комментарии, упоминания, уведомления | `/api/crm/timeline`, `/api/crm/notifications` | `list_timeline`, `add_activity`, `list_comments`, `add_comment`, `list_notifications`, `mark_notification_read` | `0018_crm_timeline` |
| `crm_attachments` | вложения к сущностям, подписанные ссылки | `/api/crm/attachments` | `upload_attachment`, `list_attachments`, `delete_attachment`, `create_attachment_download_link` | `0020_crm_attachments` |
| `crm_import_export` | импорт и экспорт CSV/XLSX | `/api/crm/imports`, `/api/crm/export` | `import_start`, `import_status`, `export` | `0021_crm_import_export` |
| `crm_dedup` | поиск и слияние дублей | `/api/crm/duplicates`, `/api/crm/merges` | `find_duplicates`, `merge_duplicates`, `list_merges` | `0022_crm_dedup` |
| `crm_webhooks` | события outbox, вебхуки, журнал доставок | `/api/crm/webhooks`, `/api/crm/webhook-deliveries` | `list_webhooks`, `get_webhook`, `create_webhook`, `update_webhook`, `delete_webhook`, `list_webhook_deliveries`, `retry_webhook_delivery` | `0023_crm_webhooks` |
| `crm_automations` | автоматизации и уведомления | `/api/crm/automations`, `/api/crm/automation-runs`, `/api/notifications` | `list_automations`, `get_automation`, `create_automation`, `update_automation`, `delete_automation`, `list_automation_runs` | `0024_crm_automations` |
| `crm_reports` | отчёты и дашборды | `/api/crm/reports` | `report_funnel`, `report_conversion`, `report_revenue`, `report_managers`, `report_overdue_tasks` | — (только чтение) |

Каждый доменный модуль объявляет зависимостями только `core` и `auth`, поэтому любой из них можно выключить независимо: его роуты и MCP-инструменты скрываются, а остальные модули продолжают работать. Взаимодействие пакетов идёт через события `crm_domain/events.py` (таймлайн и уведомления), ограничения удаления `crm_domain/hooks.py` (сделки для контактов, компаний, воронок и стадий) и публичные сервисы (`ensure_contact_exists`, `ensure_deal_exists` и т.п.).

Scopes: `crm:contacts:read/write`, `crm:companies:read/write`, `crm:pipelines:read/write`, `crm:deals:read/write`, `crm:tasks:read/write`, `crm:timeline:read/write`, `crm:jobs:read/write`, `crm:attachments:read/write`, `crm:imports:read/write`, `crm:dedup:read/write`, `crm:webhooks:read/write`, `crm:automations:read/write`, `crm:reports:read`. Они входят в валидацию `services/api_keys.py` и в legacy-ключ из `CRM_MCP_API_KEY`. Для `/api/crm/*` и `/api/jobs` проверка scope выполняется по методу и пути в `services/access.py::required_scope_for_request`.

## Модели

Все таблицы домена `TenantScoped` (обязательный `tenant_id`) и создаются миграциями `0014_crm_contacts`…`0025_user_locale`:

- `crm_companies`, `crm_contacts` — реквизиты, `owner`, теги JSON, `custom_fields` JSON, связи `contact.company_id`, мягкое удаление `deleted_at`/`deleted_by`; удаление компании или контакта с активными сделками отклоняется (`409 RECORD_IN_USE`).
- `crm_pipelines`, `crm_stages` — порядок, тип `open|won|lost`, вероятность 0–100, `required_fields`, `transitions` и `auto_transitions`.
- `crm_deals`, `crm_deal_stage_history` — заголовок, воронка/стадия, контакт/компания, `amount_minor` (целые минорные единицы) и `currency`, владелец, статус, причина проигрыша, время входа в стадию и закрытия, теги, `custom_fields`; история переходов хранит исходную и целевую стадии, `duration_seconds` и автора.
- `crm_tasks`, `crm_reminders` — привязка к контакту/компании/сделке, исполнитель, срок, приоритет, статус, мягкое удаление; напоминание с каналом `in_app`, получателем и статусом `pending|sent|cancelled`.
- `crm_activities`, `crm_comments`, `crm_mentions`, `crm_notifications` — лента активностей (звонок, письмо, встреча, заметка, системные события, комментарии), комментарии, упоминания и уведомления.
- `crm_jobs` — фоновая очередь: вид `kind`, JSON `payload`, статус `queued|running|succeeded|failed|dead`, попытки, `max_attempts`, `run_at`, блокировка `locked_by`/`locked_until`, `last_error`.
- `crm_attachments` — метаданные вложений: сущность (`entity_type`/`entity_id`), имя файла, ключ хранилища, MIME-тип, размер, sha256, автор; файлы лежат в локальном каталоге `CRM_ATTACHMENTS_DIR`.
- `crm_import_jobs` — задачи импорта: сущность, исходные данные, маппинг, режим, статус, счётчики строк и построчные ошибки. `users.locale` — локаль пользователя (миграция `0025_user_locale`).
- `crm_merge_history` — история слияний дублей; у `crm_contacts` и `crm_companies` добавлены `merged_into_id` и `external_id`, у `crm_deals` — `external_id` (миграции `0021_crm_import_export`, `0022_crm_dedup`).
- `crm_events`, `crm_webhook_subscriptions`, `crm_webhook_deliveries` — outbox событий, подписки с зашифрованным секретом, журнал доставок с попытками, кодом ответа, длительностью и ошибкой.
- `crm_automations`, `crm_automation_runs` — правила «триггер → условие → действие» и журнал запусков с результатом действий и ошибкой.

## Контакты, компании и сделки

`POST /api/crm/contacts` и `POST /api/crm/companies` принимают JSON-поля и `Idempotency-Key`; `PATCH` частично обновляет, `DELETE` мягко удаляет, `POST .../restore` восстанавливает. Списки поддерживают `q`, фильтры (`company_id`, `owner`, `tag`, для сделок также `pipeline_id`, `stage_id`, `contact_id`, `company_id`, `status`), `trash=true`, `cursor` и `limit` (1–200). `GET /api/crm/deals/aggregate` возвращает количество и сумму сделок по статусам.

MCP-инструменты `delete_contact`, `delete_company`, `delete_deal` и другие удаления требуют `confirm=true`, иначе возвращают `CONFIRMATION_REQUIRED`; `create_*`/`update_*` принимают `idempotency_key` (повтор с тем же payload возвращает первый результат, с другим — `IDEMPOTENCY_CONFLICT`). Мутации пишут аудит (`crm.contact.create`, `crm.deal.update` и т.п.) и события таймлайна.

## Воронки и стейт-машина

При старте включённый `crm_pipelines` создаёт воронку по умолчанию «Основная воронка» со стадиями «Новая» (open, 10), «В работе» (open, 50), «Оплачена» (won, 100), «Проиграна» (lost, 0). Воронка с `auto_transitions=true` разрешает переход на следующую стадию по порядку и в любую стадию `lost`; с `auto_transitions=false` действуют только пары `transitions` `[{"from_stage_id", "to_stage_id"}]`. Запрещённый переход — `409 INVALID_STAGE_TRANSITION`, стадия не меняется. Переход в `lost` требует `lost_reason` (`422 LOST_REASON_REQUIRED`); обязательные поля целевой стадии проверяются (`422 STAGE_REQUIRED_FIELDS` с `details.fields`). Каждый переход пишет `DealStageHistory` с временем в предыдущей стадии и событие `deal.stage_changed` в таймлайн.

## Задачи, напоминания, таймлайн и уведомления

Задачи (`/api/crm/tasks`) поддерживают `view=all|mine|overdue|today`, фильтры по исполнителю, статусу, приоритету, сделке/контакту/компании, поиск `q`, мягкое удаление и восстановление. При создании задачи с `remind_at` создаётся `Reminder` и задача очереди с видом `crm.task.reminder`; обработчик зарегистрирован через `ModuleSpec.job_handlers` модуля `crm_tasks`. Статус `done` отменяет ожидающие напоминания.

Таймлайн (`GET /api/crm/timeline/{entity_type}/{entity_id}`) хранит активности в хронологическом порядке с курсором; системные события пишутся автоматически при создании/изменении/удалении контактов и компаний, сделках, смене стадий и задачах. `POST .../comments` сохраняет комментарий, извлекает `@упоминания`, создаёт `Mention` и уведомление получателю; `GET /api/crm/notifications` отдаёт уведомления (фильтры `recipient`, `unread`), `POST /api/crm/notifications/{id}/read` отмечает прочитанным.

## Фоновая очередь

Модель `Job` и сервис `backend/crm_domain/task_queue/service.py` реализуют очередь: воркер запускается в `lifespan` ядра фабрикой `_queue_worker_task` модуля `task_queue` при `CRM_TASK_QUEUE_WORKER_ENABLED=true`. Захват задачи на PostgreSQL — `SELECT ... FOR UPDATE SKIP LOCKED`, на SQLite — атомарный условный `UPDATE ... RETURNING`. Ошибка обработчика возвращает задачу в очередь с экспоненциальной задержкой `base * 2^(attempts-1)` (`CRM_TASK_QUEUE_RETRY_BASE_SECONDS`); после `max_attempts` задача получает статус `dead` (dead-letter), отсутствие обработчика — `failed`. Зависшие задачи (`running` с истёкшим `locked_until`) возвращаются в очередь или в `dead` при исчерпании попыток.

Мониторинг: `GET /api/jobs` возвращает `stats`, `queue`, `dead_letter`, `items` с курсорной пагинацией и фильтрами `status`/`kind`; `POST /api/jobs/{job_id}/retry` возвращает задачу из dead-letter в очередь (`job.retry` в аудите). CLI: `crm jobs list [--status ...] [--kind ...] [--limit N]` и `crm jobs run-once`.

Переменные очереди (`backend/crm_core/config.py`): `CRM_TASK_QUEUE_WORKER_ENABLED` (`true`), `CRM_TASK_QUEUE_POLL_SECONDS` (`1.0`), `CRM_TASK_QUEUE_LOCK_SECONDS` (`300`), `CRM_TASK_QUEUE_RETRY_BASE_SECONDS` (`5`), `CRM_TASK_QUEUE_MAX_ATTEMPTS` (`3`).

## Вложения

`POST /api/crm/attachments` принимает multipart (`entity_type`, `entity_id`, `file`), `POST /api/crm/attachments/base64` — JSON с `content_base64`; список — `GET /api/crm/attachments?entity_type=&entity_id=`, удаление — `DELETE /api/crm/attachments/{attachment_id}`, ссылка — `POST /api/crm/attachments/{attachment_id}/download-link`, скачивание — `GET /api/crm/attachments/{attachment_id}/download?token=`. Права проверяются дважды: scope раздела вложения и scope родительской сущности (`crm:contacts:*`, `crm:companies:*`, `crm:deals:*`, `crm:tasks:*`). Размер ограничен `CRM_ATTACHMENT_MAX_BYTES`, тип — белым списком MIME/расширений (`pdf`, `png`, `jpeg`, `gif`, `webp`, `txt`, `csv`, `xlsx`), содержимое сверяется по сигнатуре (magic bytes). Имя файла очищается от путей и используется только для отображения; ключ хранилища генерирует сервер, path traversal исключён. Ссылка подписана HMAC-SHA256 от `CRM_SECRET_KEY` и действует `CRM_ATTACHMENT_LINK_TTL_SECONDS`; неверная/истёкшая — `403 INVALID_ATTACHMENT_LINK`. Загрузка/удаление пишут аудит (`crm.attachment.create|delete`), ссылка — `crm.attachment.download_link`, и события таймлайна `attachment.uploaded|deleted`.

## Импорт и экспорт

`POST /api/crm/imports` (multipart) и `POST /api/crm/imports/base64` запускают импорт контактов, компаний или сделок: тело задаёт `entity_type`, файл CSV/XLSX, `mapping` (колонка → поле), режим `create|upsert`, ключ upsert `email|phone|external_id`, `dry_run`. Отчёт содержит `id`, `status`, `total_rows`, `processed_rows`, `created_rows`, `updated_rows`, `skipped_rows` и `errors` (`row`, `field`, `reason`). `dry_run` проверяет строки без записи. При числе строк больше `CRM_IMPORT_INLINE_LIMIT` задача получает статус `pending` и выполняется обработчиком очереди `crm.import.process`; статус — `GET /api/crm/imports/{import_id}` и `GET /api/crm/imports`. Ограничения — `CRM_IMPORT_MAX_BYTES`, `CRM_IMPORT_MAX_ROWS`. `GET /api/crm/export?entity_type=&format=csv|xlsx` отдаёт выборку с фильтрами (`q`, `owner`, `tag`, `company_id`, `contact_id`, `pipeline_id`, `stage_id`, `status`), CSV — потоково; строки с `=`, `+`, `-`, `@`, табуляцией или CR получают префикс `'` (защита от формул). Лимит строк — `CRM_EXPORT_MAX_ROWS`. Аудит: `crm.import.start`, `crm.export`.

## Дубли и слияние

`GET /api/crm/duplicates?entity_type=contact|company&threshold=0.85` ищет группы кандидатов по нормализованным email, телефону, домену, `external_id`, паре «имя + компания» и схожести имён (`difflib.SequenceMatcher`, без внешних зависимостей). `POST /api/crm/duplicates/merge` в одной транзакции выбирает основную запись, применяет `field_rules` (`field: primary|duplicate`; по умолчанию пустые поля заполняются из дубля, теги и `custom_fields` объединяются), переносит сделки, задачи, активности, комментарии, вложения, уведомления и контакты компании, мягко удаляет дубль с `merged_into_id`, пишет `MergeHistory` и аудит `crm.contact.merge`/`crm.company.merge`. История — `GET /api/crm/merges` (фильтры `entity_type`, `entity_id`). Конфликты (тот же id, уже слитая/удалённая запись, чужой тенант) — `409 MERGE_CONFLICT`.

## Вебхуки и события

Каждое событие `crm_domain/events.py::emit` попадает в outbox `crm_events` в той же транзакции, что и изменение. Подписки — `/api/crm/webhooks` (`name`, `url`, `events`, `enabled`, `description`); секрет генерируется сервером или задаётся при создании/обновлении, хранится зашифрованным (Fernet из `CRM_SECRET_KEY`) и показывается только один раз. Доставка идёт через очередь (`crm.webhook.deliver`) с ретраями и экспоненциальной паузой очереди; запрос содержит `X-CRM-Event`, `X-CRM-Event-Id`, `X-CRM-Timestamp` и `X-CRM-Signature: sha256=HMAC(secret, "{timestamp}.{body}")`. URL проверяется: только `http(s)`, после DNS-резолва запрещены приватные, loopback, link-local, multicast и служебные адреса (`CRM_WEBHOOK_ALLOW_PRIVATE=true` разрешает для dev/тестов); таймаут `CRM_WEBHOOK_TIMEOUT_SECONDS`, чтение ответа ограничено `CRM_WEBHOOK_MAX_RESPONSE_BYTES`. Журнал — `GET /api/crm/webhook-deliveries` и `GET /api/crm/webhooks/{webhook_id}/deliveries` (`status`, `attempts`, `response_status`, `duration_ms`, `last_error`), ручной повтор — `POST /api/crm/webhook-deliveries/{delivery_id}/retry`.

## Автоматизации и уведомления

`/api/crm/automations` хранит правила `name`, `trigger_event` (событие outbox: `deal.stage_changed`, `contact.created`, `task.overdue` и т.п.), декларативные `conditions` (`all`/`any`/`not`, `field` с точечным путём, `op` из `eq|ne|in|not_in|contains|gt|gte|lt|lte|exists|empty`, `value`; без `eval`) и список `actions`. Действия: `create_task`, `add_comment`, `update_field`, `notify_user`, `send_webhook`. Запуск идёт через очередь (`crm.automation.run`) с защитой от рекурсии глубиной `CRM_AUTOMATION_MAX_DEPTH` и идемпотентностью по `event_id`; журнал — `GET /api/crm/automations/{automation_id}/runs` и `GET /api/crm/automation-runs`. Уведомления: `GET /api/notifications`, `POST /api/notifications/{notification_id}/read`, `POST /api/notifications/read-all` (in-app, непрочитанные/прочитанные; те же уведомления видны в `/api/crm/notifications`).

## Отчёты и дашборды

`GET /api/crm/reports/funnel` — стадии воронки: количество и сумма сделок по валютам, конверсия соседних стадий и среднее время в стадии из `DealStageHistory`; `GET /api/crm/reports/conversion` — конверсия по периодам (`bucket=day|week|month`); `GET /api/crm/reports/revenue` — выручка по won-сделкам по периодам и валютам раздельно (`amount_minor`); `GET /api/crm/reports/managers` — сделки, победы и суммы по менеджерам; `GET /api/crm/reports/overdue-tasks` — просроченные открытые задачи. Фильтры: `pipeline_id`, `owner`, `from`, `to`. Все отчёты считаются SQL-агрегациями без загрузки сделок в память, учитывают tenant и требуют scope `crm:reports:read`.

## i18n backend-сообщений

Каталоги сообщений — `backend/crm_core/i18n/ru.json` и `backend/crm_core/i18n/en.json` (ключ — код ошибки). `Settings` задаёт `CRM_DEFAULT_LOCALE` (по умолчанию `ru`) и `CRM_LOCALES` (по умолчанию `ru,en`). Язык ответа выбирается по `Accept-Language`, затем по `User.locale`, затем по настройке проекта `locale` (`GET/PUT /api/settings`), fallback — язык по умолчанию. Коды ошибок стабильны, локализуется поле `message`; при локали по умолчанию сохраняется исходный текст сообщения. Локаль пользователя задаётся при создании (`POST /api/users`) и меняется `PUT /api/users/{user_id}/locale`.

## Ошибки

Дополнительно к общим кодам ядра: `INVALID_STAGE_TRANSITION` (`409`), `STAGE_REQUIRED_FIELDS` (`422`), `LOST_REASON_REQUIRED` (`422`), `RECORD_IN_USE` (`409`), `ATTACHMENT_TYPE_NOT_ALLOWED` (`422`), `ATTACHMENT_CONTENT_MISMATCH` (`422`), `INVALID_ATTACHMENT_LINK` (`403`), `IMPORT_FAILED` (`422`), `WEBHOOK_URL_BLOCKED` (`422`), `MERGE_CONFLICT` (`409`).

## Переменные домена

`CRM_ATTACHMENTS_DIR` (`../attachments`), `CRM_ATTACHMENT_MAX_BYTES` (`10 МиБ`), `CRM_ATTACHMENT_LINK_TTL_SECONDS` (`300`), `CRM_IMPORT_MAX_BYTES` (`2000000`), `CRM_IMPORT_MAX_ROWS` (`5000`), `CRM_IMPORT_INLINE_LIMIT` (`200`), `CRM_EXPORT_MAX_ROWS` (`10000`), `CRM_WEBHOOK_ALLOW_PRIVATE` (`false`), `CRM_WEBHOOK_TIMEOUT_SECONDS` (`5.0`), `CRM_WEBHOOK_MAX_RESPONSE_BYTES` (`65536`), `CRM_AUTOMATION_MAX_DEPTH` (`3`), `CRM_DEFAULT_LOCALE` (`ru`), `CRM_LOCALES` (`ru,en`).

## Проверки

- `backend/tests/test_crm_domain_packages.py` — состав модулей, `enabled_modules`, скрытие маршрутов, tenant-scoped модели;
- `backend/tests/test_crm_contacts.py`, `backend/tests/test_crm_deals.py`, `backend/tests/test_crm_pipelines.py`, `backend/tests/test_crm_tasks.py`, `backend/tests/test_crm_timeline.py`;
- `backend/tests/test_crm_attachments.py`, `backend/tests/test_crm_import.py`, `backend/tests/test_crm_export.py`, `backend/tests/test_crm_dedup.py`, `backend/tests/test_crm_webhooks.py`, `backend/tests/test_crm_automations.py`, `backend/tests/test_crm_reports.py`, `backend/tests/test_i18n.py`;
- `backend/tests/test_task_queue.py` (включая `pytest -m pg` для `FOR UPDATE SKIP LOCKED`);
- MCP-сценарии — `mcp_server/tests/test_all_tools.py`, `mcp_server/tests/test_mcp_doc.py`, `mcp_server/tests/test_crm_domain_tools_modes.py`, `mcp_server/tests/test_autoservice_scenario.py` (CRM для автосервиса в режимах `http` и `embedded`), `MCP.md`.

## Связанные документы

- [api.md](api.md) — HTTP API, включая доменные маршруты и scopes;
- [mcp-tools.md](mcp-tools.md) — MCP-инструменты домена;
- [architecture.md](architecture.md) — реестр модулей и устройство ядра;
- [collections.md](collections.md) — коды ошибок и черновики.
