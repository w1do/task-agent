# HTTP API

Все маршруты — FastAPI-приложение `crm_core` (`backend/crm_core/main.py`, фабрика `create_app`, точка входа `crm_core.main:app`). Роутеры собираются из `ModuleSpec` включённых модулей реестра приложения (`backend/crm_core/modules_registry.py`, встроенные модули — `backend/crm_core/app_modules.py`); жёсткого списка `ROUTERS` нет.

## Модули приложения

Включение модулей задаёт `Settings.enabled_modules` (`CRM_ENABLED_MODULES`, список через запятую; по умолчанию все встроенные: `core`, `auth`, `keys`, `tenants`, `schema`, `records`, `modules`, `audit`, `backups`, `migrations`, `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, `crm_attachments`, `crm_import_export`, `crm_dedup`, `crm_webhooks`, `crm_automations`, `crm_reports`). `ModuleRegistry` проверяет зависимости и циклы, подключает зависимости транзитивно и возвращает модули в топологическом порядке. Модуль выключен — его маршруты не зарегистрированы и отвечают `404`, фоновые задачи не запускаются. Программный `ModuleSpec` можно зарегистрировать без правки ядра и передать реестр в `create_app(..., module_registry=...)`; `ModuleSpec` содержит роутеры, данные `mcp_tool_specs` (`name`, `scope`, `description`), миграции, фабрики фоновых задач, права, scopes и локали.

`GET /api/meta` показывает включённые модули и их возможности (`enabled_modules` — имена, `modules` — объекты с зависимостями, правами, scopes, локалями, `mcp_tool_specs`, миграциями, фоновыми задачами и маршрутами). CLI `crm modules-app list` выводит такие же данные в JSON.

## Аутентификация

Проверка в `backend/crm_core/api/deps.py::get_principal`:

| Способ | Заголовок | Кто |
|---|---|---|
| Access JWT | `Authorization: Bearer <access_token>` | человек-пользователь; при наличии `sid` проверяется, что сессия не отозвана |
| Scoped-ключ агента | `X-CRM-Agent-Key` или `X-API-Key` (также `Authorization: Bearer <ключ>`) | агент; права определяет `scopes`, `is_superadmin=false` |

Ключ агента хранится в `ApiKey` как `sha256`-хэш (`key_hash`), показывается один раз при выпуске. Его `prefix`, `scopes`, срок и отзыв сохраняются. Запись legacy-ключа из `CRM_MCP_API_KEY` создаётся при `crm init` и в `lifespan` ядра (`api_keys.ensure_legacy_key`); у неё `legacy: true` и явный список scopes: `records:read:*`, `records:write:*`, `records:delete:*`, `schema:read`, `schema:draft`, `schema:apply`, `audit:read`, `admin:*`. Аудит действий агента пишет `actor_type=agent`, `actor_id=agent`, а в `details` — `key_id` и `legacy`.

Scopes: `records:read:<collection|*>`, `records:write:<collection|*>`, `records:delete:<collection|*>`, `schema:read`, `schema:draft`, `schema:apply`, `views:read`, `views:write`, `audit:read`, `admin:*`, доменные `crm:contacts:read|write`, `crm:companies:read|write`, `crm:pipelines:read|write`, `crm:deals:read|write`, `crm:tasks:read|write`, `crm:timeline:read|write`, `crm:jobs:read|write`, `crm:attachments:read|write`, `crm:imports:read|write`, `crm:dedup:read|write`, `crm:webhooks:read|write`, `crm:automations:read|write`, `crm:reports:read`. Проверка scope выполняется в зависимости `get_principal` по методу и пути запроса; отказ — `403 FORBIDDEN_SCOPE` с `details.required_scope` и записью отказа в аудит (`operation=auth.scope`). Отозванный или истёкший ключ даёт `401 UNAUTHORIZED` и запись `auth.agent_key`. Неизвестный/неверный ключ — `401`.

### Тенанты и изоляция

Все таблицы домена (`collections`, `fields`, `records`, `drafts`, `menu_items`, `users`, `roles`, `api_keys`, `audit_log`, `settings` и остальные модели) содержат обязательный `tenant_id` со ссылкой на `tenants`. Запросы сервисов фильтруются по тенанту текущего principal на уровне сессии SQLAlchemy (`backend/crm_core/tenancy.py`): пользователь или ключ агента принадлежит своему тенанту, чужие записи по id дают `404 NOT_FOUND`, а явный выбор чужого тенанта — `403 FORBIDDEN`. Уникальные ключи (slug коллекции, email пользователя, метка меню, уникальные поля записей, `idempotency_key` черновика, имена ролей, префиксы/хэши ключей) составные с `tenant_id`.

Существует тенант по умолчанию `default` (id `1`): без заголовка `X-Tenant` вся работа идёт в нём, однодоменное поведение не меняется. Платформенный суперадминистратор (`is_superadmin=true`) может выбрать тенант заголовком `X-Tenant: <slug>`; для обычного пользователя и ключа агента другой тенант запрещён. Вход (`POST /api/auth/login`) определяет тенант по `X-Tenant` или `default`, поэтому одинаковый email может существовать в разных тенантах. Создание и список тенантов — `GET/POST /api/tenants` (только пользователь с `is_superadmin=true`, не scoped-ключ) и CLI `crm tenants create --slug <slug> --name <имя>` / `crm tenants list`. При миграции `0011_tenancy` существующие данные получают тенант `default`.

Получить токен:

```bash
curl -s -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"<CRM_SUPERADMIN_PASSWORD>"}'
```

`POST /api/auth/login` возвращает прежние поля (`access_token`, `token_type`, `expires_in`, `user`) и добавляет `refresh_token` и `refresh_expires_in`. Пользователь и ключ агента: `GET /api/auth/me` (добавлены `scopes`, `key_id`, `legacy_key`).

### Жизненный цикл аутентификации — `api/auth.py`

- `POST /api/auth/login` — вход; при неудаче счётчик `User.failed_login_attempts` растёт, при `CRM_LOGIN_MAX_ATTEMPTS` ставится `locked_until` и возвращается `429 TOO_MANY_ATTEMPTS` с `retry_after_seconds`; успешный вход сбрасывает счётчик и создаёт сессию `AuthSession` + refresh-токен с хэшем.
- `POST /api/auth/refresh` — тело `{"refresh_token": "..."}`; ротация refresh-токена в той же сессии, новый `access_token`/`refresh_token`/`expires_in`/`refresh_expires_in`/`user`. Повторное предъявление уже использованного/отозванного refresh-токена отзывает всю сессию (семью) и возвращает `401` с `details.reuse_detected=true`.
- `POST /api/auth/logout` — с access-токеном; тело `{"refresh_token": "..."}` отзывает указанную сессию, без тела — все сессии пользователя. Access-токены отозванной сессии отклоняются (`401`).
- `POST /api/auth/password` — тело `{"current_password", "new_password"}`; проверяет старый пароль и минимальную длину (`CRM_PASSWORD_MIN_LENGTH`), отзывает все сессии пользователя; `{"password_changed": true}`.
- `POST /api/auth/password/reset` (алиас `POST /api/auth/reset-password`) — публичный одноразовый сброс по токену: `{"token", "new_password"}`; токен хранится хэшем, срок `CRM_PASSWORD_RESET_TTL_SECONDS`, повтор `401`.
- `POST /api/users/{user_id}/reset-password` — суперадминистратор выпускает одноразовый токен и получает его в ответе (`{"token", "expires_in", "user_id"}`), без SMTP.

### Ключи агента — `api/keys.py` (префикс `/api/keys`)

Только суперадминистратор (`access.require_superadmin`).

- `GET /api/keys` — `{"items": [{"id", "name", "prefix", "scopes", "legacy", "expires_at", "revoked_at", "last_used_at", "created_by", "created_at"}], "total"}`; значение ключа и хэш не возвращаются.
- `POST /api/keys` → `201` — тело `{"name", "scopes", "expires_in_days"?}`; в ответе единственный раз приходит `key`.
- `DELETE /api/keys/{key_id}` — отзыв (`revoked_at`), последующие запросы ключом → `401` и аудит `auth.agent_key`.

### Роли — `api/roles.py` (префикс `/api/roles`)

Только суперадминистратор. Роль — именованный набор прав `{"collection", "can_read", "can_write", "field_read_allow"?, "field_read_deny"?, "field_write_allow"?, "field_write_deny"?, "row_rules"?}`.

- `GET /api/roles`, `POST /api/roles` → `201`, `GET /api/roles/{role_id}`, `PUT /api/roles/{role_id}`, `DELETE /api/roles/{role_id}` → `204`.
- `PUT /api/users/{user_id}/roles` — тело `{"role_ids": [...]}` назначает роли пользователю; `GET /api/users/{user_id}/roles` — список.
- `POST /api/users/{user_id}/roles/{role_id}` и `DELETE /api/users/{user_id}/roles/{role_id}` — назначить/снять одну роль.

### Тенанты — `api/tenants.py` (префикс `/api/tenants`)

Только платформенный суперадминистратор (`is_superadmin=true`), scoped-ключ получает `403 FORBIDDEN`:

- `GET /api/tenants` — `{"items": [{"id", "slug", "name", "created_at"}], "total"}`.
- `POST /api/tenants` → `201` — тело `{"slug", "name"}`; слаг латиницей `[a-z0-9-]`, дубликат → `409 NAME_CONFLICT`, неверный слаг → `422 VALIDATION_ERROR`.

## Формат ошибок и трассировка

Каждый ответ содержит заголовки `X-Request-ID` и `X-Trace-ID`. Значения берутся из одноимённых заголовков запроса, а если их нет — генерируются `uuid4().hex` (`main.py::_register_request_context`).

Ошибки приводятся к виду `{"error": {"code", "message", "details", "trace_id"}}` (`main.py::_register_error_handlers`, `errors.py::error_body`); `error.trace_id` совпадает с `X-Trace-ID` ответа.

- `CrmError` — код и статус из исключения (коды — в [collections.md](collections.md#коды-ошибок));
- `RequestValidationError` → `422`, `VALIDATION_ERROR`, `details.errors`;
- HTTP-ошибки → `401 UNAUTHORIZED`, `403 FORBIDDEN`, `404 NOT_FOUND`, `405 METHOD_NOT_ALLOWED`; прочие коды ≥ 500 → `INTERNAL_ERROR`, остальные → `HTTP_ERROR`;
- `403 FORBIDDEN_SCOPE` — вызов ключом агента вне его scopes (`details.required_scope`); `403 FORBIDDEN` — нет прав на коллекцию/поле/запись или чужой тенант; `429 TOO_MANY_ATTEMPTS` — блокировка входа; `429 RATE_LIMITED` — превышен rate limit (`Retry-After`); `413 PAYLOAD_TOO_LARGE` — тело больше `CRM_MAX_BODY_BYTES`;
- необработанное исключение → `500`, `internal_error`, `details: {}`; traceback и секреты в ответ не попадают, исключение пишется в лог с `trace_id`;
- поле `message` локализуется каталогами `backend/crm_core/i18n/ru.json`/`en.json` по `Accept-Language`, `User.locale` и настройке проекта `locale`; код ошибки остаётся стабильным, fallback — `CRM_DEFAULT_LOCALE`.

## Сетевая защита

Реализация — `backend/crm_core/http_security.py`, подключение в `backend/crm_core/main.py`.

- **Rate limit** — по IP и по субъекту (хэш ключа агента или Bearer-токена), отдельные более жёсткие лимиты для `POST /api/auth/login`, `/api/auth/refresh` и сброса пароля. Окно и лимиты задаются в `Settings`: `CRM_RATE_LIMIT_WINDOW_SECONDS`, `CRM_RATE_LIMIT_IP_REQUESTS`, `CRM_RATE_LIMIT_SUBJECT_REQUESTS`, `CRM_RATE_LIMIT_LOGIN_REQUESTS`, `CRM_RATE_LIMIT_RESET_REQUESTS`, `CRM_RATE_LIMIT_ENABLED`. Хранилище — in-memory реализация `InMemoryRateLimiter` за протоколом `RateLimiter` (замена на Redis — другая реализация интерфейса). Превышение — `429 RATE_LIMITED` с заголовком `Retry-After` и обычным конвертом ошибки.
- **CORS** — белый список источников `CRM_CORS_ORIGINS` (через запятую). С `allow_credentials=true` значение `*` отбрасывается и не выдаётся; источник вне списка не получает CORS-заголовков, preflight отвечает `400`.
- **Security-заголовки** — `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'`; при `CRM_HSTS_ENABLED=true` добавляется `Strict-Transport-Security: max-age=31536000; includeSubDomains`. Заголовки есть и у ошибочных ответов, включая `429` и `413`.
- **Ограничение тела** — `CRM_MAX_BODY_BYTES` (по умолчанию 1 МиБ); превышение по `Content-Length` или фактическому потоку даёт `413 PAYLOAD_TOO_LARGE` до выполнения операции.
- **X-Forwarded-For** — учитывается только если непосредственный клиент входит в `CRM_TRUSTED_PROXIES` (список IP/сетей/имён через запятую); иначе берётся адрес соединения, и поддельный заголовок не обходит лимит. `X-Request-ID` и `X-Trace-ID` очищаются от управляющих символов и ограничиваются 128 символами, поэтому не инъектируют в логи и заголовки ответа.

## Эндпоинты

### Проверка состояния
Без аутентификации (`api/health.py`):
- `GET /health` → `200 {"status": "ok"}`; БД не проверяется.
- `GET /ready` → `SELECT 1` и сверка ревизии Alembic с head: `200 {"status": "ready"}` либо `503` с ошибкой `not_ready` (`details: {}` при недоступной БД, `details: {"current", "head"}` при отставании миграций).

### Бэкапы — `api/backups.py` (префикс `/api/backups`)
Только суперадминистратор или ключ агента со scope `admin:*` (`access.require_superadmin`). Подробности — в [backup.md](backup.md).
- `GET /api/backups` — `{"items": [{"id", "created_at", "size", "sha256", "kind"}], "total": N}`, новые сверху.
- `POST /api/backups` → `201` — создать копию, ответ — метаданные копии.
- `POST /api/backups/{backup_id}/verify` — проверить копию восстановлением во временную базу; ответ `{"id", "ok", "kind", "sha256", "table_counts", "alembic_version"}`.
- `POST /api/backups/{backup_id}/restore` — тело `{"confirm": true}` (иначе `409 CONFIRMATION_REQUIRED`); ответ — метаданные копии.

### Доменный слой CRM — `api/crm` и `api/jobs`

Подробное описание моделей, стейт-машины, напоминаний и очереди — в [crm-domain.md](crm-domain.md). Доменные маршруты требуют scopes `crm:<раздел>:read` для `GET` и `crm:<раздел>:write` для остальных методов; для ключа агента это проверяется в `get_principal`.

- `GET/POST /api/crm/contacts`, `GET/PATCH/DELETE /api/crm/contacts/{contact_id}`, `POST /api/crm/contacts/{contact_id}/restore` — контакты: поиск `q`, фильтры `company_id`, `owner`, `tag`, `trash`, курсор `cursor`/`limit`; `POST`/`PATCH`/`DELETE` принимают `Idempotency-Key`.
- `GET/POST /api/crm/companies`, `GET/PATCH/DELETE /api/crm/companies/{company_id}`, `POST /api/crm/companies/{company_id}/restore` — компании; удаление компании с активными сделками → `409 RECORD_IN_USE`.
- `GET/POST /api/crm/deals`, `GET/PATCH/DELETE /api/crm/deals/{deal_id}`, `POST /api/crm/deals/{deal_id}/restore`, `POST /api/crm/deals/{deal_id}/stage` — сделки: сумма `amount_minor` (целые минорные единицы) и `currency`, связи `contact_id`/`company_id`, `pipeline_id`/`stage_id`, `owner`, `status`, `tags`, `custom_fields`; перевод по стадиям возвращает `409 INVALID_STAGE_TRANSITION`, `422 LOST_REASON_REQUIRED` или `422 STAGE_REQUIRED_FIELDS`.
- `GET /api/crm/deals/{deal_id}/stage-history` — история стадий со временем в стадии; `GET /api/crm/deals/aggregate` — количество и сумма по статусам.
- `GET/POST /api/crm/pipelines`, `GET/PATCH/DELETE /api/crm/pipelines/{pipeline_id}`, `POST /api/crm/pipelines/{pipeline_id}/stages`, `PATCH/DELETE /api/crm/pipelines/{pipeline_id}/stages/{stage_id}` — воронки со стадиями (порядок, тип `open|won|lost`, вероятность, `required_fields`) и правилами переходов `transitions`/`auto_transitions`.
- `GET/POST /api/crm/tasks`, `GET/PATCH/DELETE /api/crm/tasks/{task_id}`, `POST /api/crm/tasks/{task_id}/restore` — задачи; выборки `view=all|mine|overdue|today`, фильтры и поиск; `remind_at` создаёт напоминание и задачу очереди. `GET/POST /api/crm/reminders`, `DELETE /api/crm/reminders/{reminder_id}` — напоминания.
- `GET /api/crm/timeline/{entity_type}/{entity_id}` — лента активностей с курсором; `POST /api/crm/timeline/{entity_type}/{entity_id}/activities` — звонок/письмо/встреча/заметка; `GET/POST /api/crm/timeline/{entity_type}/{entity_id}/comments` — комментарии с `@упоминаниями`; `GET /api/crm/notifications`, `POST /api/crm/notifications/{notification_id}/read` — уведомления.
- `GET /api/jobs` — статистика очереди и dead-letter (`stats`, `queue`, `dead_letter`, `items`, `total`, `limit`, `next_cursor`), фильтры `status`, `kind`; `POST /api/jobs/{job_id}/retry` — повтор задачи из dead-letter (`job.retry` в аудите).
- Вложения: `POST /api/crm/attachments` (multipart `entity_type`, `entity_id`, `file`), `POST /api/crm/attachments/base64`, `GET /api/crm/attachments?entity_type=&entity_id=`, `DELETE /api/crm/attachments/{attachment_id}`, `POST /api/crm/attachments/{attachment_id}/download-link`, `GET /api/crm/attachments/{attachment_id}/download?token=`. Лимиты и типы — в [crm-domain.md](crm-domain.md#вложения).
- Импорт/экспорт: `POST /api/crm/imports` (multipart с `mapping`, `mode`, `upsert_key`, `dry_run`), `POST /api/crm/imports/base64`, `GET /api/crm/imports`, `GET /api/crm/imports/{import_id}`, `GET /api/crm/export?entity_type=&format=csv|xlsx` (фильтры `q`, `owner`, `tag`, `company_id`, `contact_id`, `pipeline_id`, `stage_id`, `status`; CSV потоковый, ячейки с формулами экранируются префиксом `'`).
- Дубли: `GET /api/crm/duplicates?entity_type=contact|company&threshold=`, `POST /api/crm/duplicates/merge` (тело `entity_type`, `primary_id`, `duplicate_id`, `field_rules`), `GET /api/crm/merges`.
- Вебхуки: `GET/POST /api/crm/webhooks`, `GET/PATCH/DELETE /api/crm/webhooks/{webhook_id}`, `GET /api/crm/webhooks/{webhook_id}/deliveries`, `GET /api/crm/webhook-deliveries`, `POST /api/crm/webhook-deliveries/{delivery_id}/retry`; секрет подписки показывается один раз, подпись `X-CRM-Signature` — HMAC-SHA256 с `X-CRM-Timestamp`.
- Автоматизации: `GET/POST /api/crm/automations`, `GET/PATCH/DELETE /api/crm/automations/{automation_id}`, `GET /api/crm/automations/{automation_id}/runs`, `GET /api/crm/automation-runs`. Уведомления: `GET /api/notifications`, `POST /api/notifications/{notification_id}/read`, `POST /api/notifications/read-all`.
- Отчёты: `GET /api/crm/reports/funnel`, `GET /api/crm/reports/conversion`, `GET /api/crm/reports/revenue`, `GET /api/crm/reports/managers`, `GET /api/crm/reports/overdue-tasks` (фильтры `pipeline_id`, `owner`, `from`, `to`, `bucket`); требуют `crm:reports:read`.

### Служебные
- `GET /api/meta` — метаданные ядра (`api/meta.py`): `core_version`, `api_version`, `status`, `enabled_modules` и `modules` с возможностями включённых модулей приложения.
- `GET /api/migrations` — задачи фоновой миграции записей (`api/migrations.py`, модель `MigrationJob`, таблица `migration_jobs`, Alembic `0006_background_migrations`): `status` (`pending`, `running`, `completed`, `failed`), `collection`, `limit` (до 200), `offset`. Только суперадминистратор (ключ агента тоже). Ответ: `{"items": [{"id", "collection", "collection_id", "operation", "status", "total", "processed", "batch_size", "schema_version", "error", "created_at", "started_at", "finished_at", "updated_at"}], "total", "limit", "offset"}`.
- `GET /api/catalog` — каталог коллекций, полей и модулей (JSON); `GET /api/catalog.md` — тот же каталог в Markdown (`api/catalog.py`).
- `GET /api/navigation` — меню, разделы и хлебные крошки, строятся из данных (`services/navigation.py`). Ответ: `{"menu", "sections", "warnings"}`. Пункты меню и разделы содержат флаги `can_read` и `can_write` по правам текущего пользователя; группы меню без коллекции — `can_read: true`, `can_write: false`; без ограничения прав оба флага `true`. Хлебная крошка раздела ведёт на `/c/{slug}`, группа — на `/`, корень — `{"label": "Главная", "href": "/"}`. Пункты меню со ссылкой на несуществующую коллекцию не отдаются, а попадают в `warnings` с кодом `INVALID_REFERENCE`.
- `GET /api/audit` — журнал аудита (только чтение, `api/audit.py`).

### Коллекции — `api/collections.py`
- `GET /api/collections`
- `GET /api/collections/{slug}`
- `GET /api/collections/{slug}/versions`
- `POST /api/collections/{slug}/rollback` — только суперадминистратор; создаёт черновик отката с `rollback_version`, не применяет его. При применении восстанавливаются схема и значения полей из снапшота данных целевой версии (если снапшота нет, preview предупреждает `ROLLBACK_DATA_MISSING`, см. [collections.md](collections.md#откат)). Переименования восстанавливаются операциями `rename_field` / `rename_collection` с сохранением значений (см. [collections.md](collections.md#переименование)).

При правах на поля `GET /api/collections`, схема коллекции, навигация и каталог показывают только доступные на чтение поля. Скрытые поля также вырезаются из `data` записей, `expanded`/`lookup`, истории версий и diff аудита, недоступны в фильтрах/сортировке (см. ниже).

Поле в ответах `GET /api/collections`, `GET /api/collections/{slug}`, навигации и каталоге содержит `ui_schema` — объект виджета `{"widget", "props", "list_cell", "filter"}`: базовую схему из манифеста модуля поля и динамические значения хука `module.ui_schema(config)` (например, `props.options` у `status`, `widget: textarea` у многострочного `text`, `props.target` у `ref`). Поля, скрытые правами на чтение, в ответ не попадают вместе с их `ui_schema`. Подробно — в [field-modules.md](field-modules.md#ui_schema).

### Представления — `api/views.py`
- `GET /api/collections/{slug}/views` — представления коллекции: свои и общие (`shared`), доступные по праву чтения коллекции; параметры `limit`, `offset` необязательны. Ответ `{"items": [{"id", "collection", "collection_id", "name", "kind", "config", "owner", "shared", "is_default", "created_at", "updated_at"}], "total", "limit", "offset"}`. Виды: `table`, `kanban`, `calendar`, `cards`. Представления, конфигурация которых ссылается на скрытые правами поля, в ответ не попадают; чужие личные представления недоступны (`404 NOT_FOUND`).
- `POST /api/collections/{slug}/views` → `201` — создать представление: тело `{"name", "kind", "config", "shared", "is_default"}`; `config` — объект из `filters`, `sort`, `columns`, `group_by`, `date_field`, `card_fields`. Личное представление создаёт любой пользователь с чтением коллекции, общее (`shared=true`) — только суперадминистратор или ключ со scope записи схемы (`schema:draft`/`schema:apply`/`admin:*`), иначе `403 FORBIDDEN`.
- `GET /api/collections/{slug}/views/{view_id}` — представление (своё или общее).
- `PATCH /api/collections/{slug}/views/{view_id}`, `PUT /api/collections/{slug}/views/{view_id}` — изменить переданные поля представления; для общего представления нужно право записи схемы.
- `DELETE /api/collections/{slug}/views/{view_id}` — удалить; ответ `{"deleted": true, "id", "collection", "name"}`; общее представление удаляет только обладатель права записи схемы.
- `PUT /api/collections/{slug}/views/{view_id}/default` и `PUT /api/collections/{slug}/views/default` (тело `{"view_id"}`) — назначить представление по умолчанию для его владельца; прежнее значение `is_default` у других представлений того же владельца снимается.
- Конфигурация проверяется по схеме коллекции: все ключи полей в `columns`, `card_fields`, `group_by`, `date_field`, `filters`, `sort` должны существовать и не быть скрыты правами (иначе `422 VALIDATION_ERROR`, для скрытых — `details.code = "field_forbidden"`); `filters` и `sort` проверяются тем же whitelist и операторами, что список записей; `group_by` обязателен для `kanban` и должен быть полем `status`/`ref`/select-виджетом (`details.code = "not_groupable"`), `date_field` обязателен для `calendar` и должен быть date/datetime (`details.code = "not_date"`); неизвестные ключи `config` отклоняются.
- При удалении поля коллекции ссылки на него чистятся из конфигурации представлений, а представления, потерявшие обязательный `group_by` (kanban) или `date_field` (calendar), удаляются; при удалении коллекции её представления удаляются.
- Мутации пишут аудит `view.create`, `view.update`, `view.delete`, `view.default`. Таблица `views` — модель `View` (`backend/crm_core/models.py`), миграция `0026_views`, модели tenant-aware.
- MCP-инструменты: `list_views`, `get_view`, `create_view`, `update_view`, `delete_view` (scopes `views:read`/`views:write`).

### Записи — `api/records.py`
- `GET /api/collections/{slug}/records` — список с фильтрами, поиском, сортировкой и пагинацией (ниже); `trash=true` — корзина, `include`/`expand` — раскрытие связей.
- `POST /api/collections/{slug}/records` → `201` — создать запись; заголовок `Idempotency-Key` возвращает тот же результат при повторе с теми же аргументами и `409 IDEMPOTENCY_CONFLICT` при других аргументах.
- `GET /api/collections/{slug}/board?group_by=<поле>` — доска kanban: записи, сгруппированные по значению поля (`status`/`ref`/select-виджет), с количеством в каждой колонке и курсорной пагинацией внутри колонки. Параметры: `group_by` (обязателен), `filter` (повторяется, формат списка записей), `q`, `sort`, `column` (значение группы; пустая строка — колонка без значения), `cursor` (курсор выбранной колонки из её `next_cursor`; без `column` → `422`), `limit` (записей в колонке, до 200), `include`/`expand`. Ответ: `{"collection", "group_by", "field": {"key", "label", "type", "config", "ui_schema"}, "columns": [{"value", "label", "color", "count", "items", "next_cursor"}], "total", "limit"}`. Колонки строятся из `config.options` поля (включая пустые) и фактических значений; записи фильтруются правами на поля, row-level правилами и tenant. Скрытое поле группировки или фильтра → `422 VALIDATION_ERROR` (`details.code = "field_forbidden"`), неподходящее поле → `details.code = "not_groupable"`.
- `GET /api/collections/{slug}/aggregate` — агрегации по полям коллекции: `metric` (повторяется; `count`, `count:поле`, `sum:поле`, `avg:поле`, `min:поле`, `max:поле`) или `metrics`, `group_by` (одно поле), `bucket`/`date_bucket` (`day`/`month` для date-полей), `filter` и `q` в формате списка записей. Мягко удалённые записи не учитываются, права — как у чтения (`require_read`). Ответ: `{"collection", "group_by", "bucket", "metrics", "groups": [{"key", "metrics"}]}`; агрегации по полям JSON идут SQL-запросами, по вычисляемым `lookup`/`rollup` — пакетно через `RecordResolver`. Неизвестное поле/функция/интервал → `422 VALIDATION_ERROR`.
- `GET /api/collections/{slug}/records/{record_id}` — запись с `data`, `schema_version`, `deleted_at`, `deleted_by` и вычисленными `lookup`/`rollup`; `include`/`expand` добавляет секцию `expanded`.
- `PATCH /api/collections/{slug}/records/{record_id}` — частичное обновление (поля сливаются с существующей записью); при ошибке валидации любого поля запись не меняется, неизвестные ключи дают явную ошибку, поля `lookup`/`rollup` только для чтения; поддерживает `Idempotency-Key`.
- `PUT /api/collections/{slug}/records/{record_id}`
- `DELETE /api/collections/{slug}/records/{record_id}` → `204` — мягкое удаление (`deleted_at`, `deleted_by`), правило `on_delete` ссылающихся полей применяется в той же транзакции; `restrict` → `409 RECORD_IN_USE`; поддерживает `Idempotency-Key`.
- `POST /api/collections/{slug}/records/bulk-create`, `POST /api/collections/{slug}/records/bulk-update`, `DELETE /api/collections/{slug}/records/bulk-delete` — bulk-операции над записями: тело `{"records": [...], "mode": "atomic|partial"}` (для обновления `items`/`records` с `{id, data}`, для удаления `record_ids`); число записей ограничено `bulk_max_records` в `Settings` (`CRM_BULK_MAX_RECORDS`/`CRM_MCP_BULK_LIMIT`), `atomic` откатывает всё при ошибке, `partial` возвращает `results` с `ok`, `record` или `error`; поддерживают `Idempotency-Key`.
- `GET /api/search?q=&collections=&limit=&cursor=` — поиск одним запросом по всем доступным или перечисленным коллекциям с учётом прав, tenant и row-level: на PostgreSQL используется `search_tsv`, на SQLite — `LIKE`; ответ `{"query", "total", "limit", "items", "collections": [{"slug", "total", "items"}], "next_cursor"}`.
- `POST /api/collections/{slug}/records/{record_id}/restore` — восстановить запись из корзины; проверяются `unique` и ref-цели, ответ — запись.
- `DELETE /api/collections/{slug}/records/{record_id}/purge?confirm=true` → `204` — окончательно удалить запись из корзины; без `confirm=true` → `409 CONFIRMATION_REQUIRED`, запись не из корзины → `422 VALIDATION_ERROR` (`details.code = not_in_trash`), нужно право управления разделом (суперадминистратор или `can_write`).
- `GET /api/collections/{slug}/records/{record_id}/versions` — история версий записи: `items` (новые сверху, `version`, `operation`, `before`, `after`, `actor_type`, `actor_id`, `created_at`), `current_version`, `record_id`, `collection`, `total`.
- `POST /api/collections/{slug}/records/{record_id}/versions/{version}/rollback?confirm=true` — откат к версии; без `confirm=true` → `409 CONFIRMATION_REQUIRED`, значения проверяются текущей схемой, создаётся новая версия `rollback`, ответ — запись.

Права на поля и строки (`CollectionPermission` и роли): `field_read_allow`/`field_read_deny` и `field_write_allow`/`field_write_deny` скрывают поля на чтение и запрещают их запись (`403 FORBIDDEN` с `details.fields`); скрытое поле в `filter`/`sort`/метрике/`group_by` даёт `422 VALIDATION_ERROR` с `details.code=field_forbidden`. `row_rules` — список условий `{"field", "op", "value"}` (`op`: `eq`/`ne`/`contains`/`gt`/`gte`/`lt`/`lte`), где `field="owner"`/`created_by` сравнивается с текущим пользователем при значении `{{user.id}}`/`{{user.email}}`/`current_user`; условия добавляются SQL-фильтром в список и агрегации, проверяются в `get_record`, `create`, `update`, `delete` (`403 FORBIDDEN` для чужой записи). Права из прямого `CollectionPermission` и ролей объединяются.

#### Раскрытие связей (`include` / `expand`)

Параметры `include` и `expand` принимают список полей (повторяемый параметр или через запятую) и работают для списка и `GET` записи. Допустимы поля `ref`, `ref_many`, `lookup`, `rollup`; для `ref`/`ref_many` поддерживаются вложенные пути через точку (`company.owner`), максимальная глубина — 3 (`MAX_INCLUDE_DEPTH`, при превышении `422 VALIDATION_ERROR` с `details.max_depth`). В ответе записи появляется `expanded`: для `ref` — сериализованная связанная запись или `null`, для `ref_many` — список записей, для `lookup`/`rollup` — вычисленное значение. Значения `lookup`/`rollup` также всегда присутствуют в `data`; вычисление и раскрытие идут пакетными SQL-запросами по наборам id и не зависят от числа строк выборки.

Ограничения полей (`unique`, `default`, `computed`, строгий `required`, `max_length`) и `schema_version` описаны в [collections.md](collections.md#ограничения-полей-и-версия-схемы-записи).

#### Параметры списка записей

Реализация — `backend/crm_core/api/records.py::list_records` и `services/records.py::list_records`.

| Параметр | Значение по умолчанию | Описание |
|---|---|---|
| `filter` (повторяется) | — | условие в формате `key:op:value` |
| `q` | — | полнотекстовый поиск по значениям `data`: на PostgreSQL — generated-колонка `search_tsv @@ websearch_to_tsquery` с конфигурацией `CRM_SEARCH_CONFIG` (`russian`/`simple`) и GIN-индексом `ix_records_search_tsv`, на SQLite — `LIKE` без учёта регистра с экранированием |
| `sort` | `id` по возрастанию | список ключей через запятую; префикс `-` — по убыванию; whitelist — поля схемы и `id`, `created_at`, `updated_at` |
| `cursor` | — | opaque base64url-курсор из `next_cursor` предыдущего ответа; подписан и проверяется (`details.code = invalid_cursor` → `422 VALIDATION_ERROR`) |
| `limit` | `50` | минимум `1`, максимум `200` (`MAX_LIMIT`) |
| `offset` | `0` | сдвиг, отрицательные значения приводятся к `0` |
| `trash` | `false` | `true` — только записи корзины (`deleted_at` заполнен) |
| `include` / `expand` (повторяются) | — | поля связей для раскрытия в `expanded` (см. выше) |

Операторы фильтра (`FILTER_OPERATORS`): `eq`, `ne`, `contains`, `gt`, `gte`, `lt`, `lte`. Для полей числовых модулей сравнение численное, для остальных — текстовое; `contains` не зависит от регистра и экранирует `%`, `_`, `\` (`ESCAPE '\'`), как и поиск `q` на SQLite. Поля фильтра — whitelist: поля схемы и служебные `id`, `created_at`, `updated_at`. Неизвестное поле, оператор или нечисловое значение для числового поля → `VALIDATION_ERROR` с перечнем допустимых значений в `details`. Фильтры и сортировка по вычисляемым связям `lookup`/`rollup` поддерживаются: значения считаются пакетно (`services/relations.py`) и применяются сервисом записей; для них курсорная пагинация не применяется.

Сортировка: системные ключи `id`, `created_at`, `updated_at` (`SYSTEM_SORT_KEYS`) или поля коллекции. Неизвестный ключ → `VALIDATION_ERROR`. Курсор — keyset по `(значение сортировки, id)`; `next_cursor` возвращается, пока есть следующая страница, `offset`/`limit` остаются обратно совместимыми. Поля с `config.indexed=true` в фильтрах и сортировке используют то же JSON-выражение, по которому создан индекс.

Ответ: `{"items": [...], "total": N, "limit": L, "offset": O, "next_cursor": C | null}`.

Пример:

```bash
curl -s "http://localhost:8000/api/collections/deals/records?filter=amount:gte:1000&filter=status:eq:won&sort=-amount&limit=20" \
  -H "Authorization: Bearer $TOKEN"
```

> Имена `deals`, `amount`, `status` — примеры; реальные ключи см. `GET /api/collections/{slug}`.

### Черновики — `api/drafts.py` (префикс `/api/drafts`)
- `POST /api/drafts` → `201` — создать черновик; поддерживаются `base_version`, `idempotency_key`, `note`, `auto` (`auto: true/false` переопределяет настройку авторежима для этого запроса). Для многоколлекционного черновика возвращается `base_versions` по целевым коллекциям. Поддерживаются операции `rename_field` и `rename_collection` (и алиасы `field.rename` / `collection.rename`).
- `GET /api/drafts` — список с полем `total`, которое равно реальному числу черновиков с учётом фильтра `status` (`count_drafts`); `GET /api/drafts/{draft_id}`
- `GET /api/drafts/{draft_id}/preview` — предпросмотр с классификацией `additive` / `destructive`.
- `PATCH /api/drafts/{draft_id}`
- `POST /api/drafts/{draft_id}/apply` — тело с подтверждением деструктивных изменений; перед деструктивными операциями снимается снапшот данных, `field.remove` удаляет ключ из записей, `field.type_change` мигрирует значения обработчиком модуля (см. [collections.md](collections.md#жизненный-цикл-черновика) и [collections.md](collections.md#снапшоты-данных)). Для коллекций больше `CRM_MIGRATION_INLINE_LIMIT` записей миграция уходит в фоновую задачу `MigrationJob` (результат содержит `migrations` с `id` и статусом), маленькие коллекции мигрируют синхронно. Preview содержит `indexes` — планируемые создания/удаления/пересоздания индексов `indexed`-полей.
- `POST /api/drafts/{draft_id}/reject`

### Схема — `api/schema.py` (префикс `/api/schema`)
- `POST /api/schema/generate` → `201` — черновик по текстовому описанию; только суперадминистратор (`access.require_superadmin`). Тело: `prompt`, опционально `idempotency_key`. Ответ: `{"draft", "preview"}`. Эвристика без LLM, см. `services/schema_gen.py`.

### Пользователи — `api/users.py` (префикс `/api/users`)
Все операции — только суперадминистратор (`access.require_superadmin`).
- `GET /api/users`, `POST /api/users` → `201`, `GET /api/users/{user_id}`
- `PUT /api/users/{user_id}/permissions` — тело: `collection` (slug), `can_read`, `can_write`, опционально `field_read_allow`, `field_read_deny`, `field_write_allow`, `field_write_deny`, `row_rules`. При `can_write` без `can_read` чтение включается автоматически; непереданные права на поля не стирают сохранённые.
- `DELETE /api/users/{user_id}/permissions/{slug}` → `204`
- `PUT /api/users/{user_id}/roles` — тело `{"role_ids": [...]}`; `GET /api/users/{user_id}/roles` — роли пользователя.
- `PUT /api/users/{user_id}/locale` — локаль пользователя `{"locale": "ru|en|null"}`; создание пользователя принимает `locale`.
- `POST /api/users/{user_id}/reset-password` — одноразовый токен сброса (см. выше).

Создание пользователя: `password` не короче `CRM_PASSWORD_MIN_LENGTH` (по умолчанию 8), `email` нормализуется в нижний регистр, дубликат → `NAME_CONFLICT`. Ответ содержит `permissions` (с полями `field_*` и `row_rules`) и `roles`, а также `locked_until`.

### Модули полей — `api/modules.py` (префикс `/api/modules`)
- `GET /api/modules` — каталог модулей (у каждого `sha256` файла `module.py` и `manifest_sha256`), списки `active` / `rejected` (в `rejected` также `untrusted_changed`).
- `GET /api/modules/registrations` — состояние из таблицы `module_registrations` с `sha256`.
- `POST /api/modules/rescan?confirm=true` — перечитать каталог из allowlist и синхронизировать БД; без `confirm=true` → `409 CONFIRMATION_REQUIRED`. Новый или изменённый модуль получает статус `untrusted_changed` и не исполняется.
- `POST /api/modules/{name}/register?confirm=true` — вернуть статус одного модуля (для нового/изменённого — `untrusted_changed`); отклонённый модуль → `MODULE_REJECTED`; без подтверждения → `409`.
- `POST /api/modules/{name}/trust?confirm=true` — проверить AST/манифест, записать текущие хэши в `ModuleTrust` и перезагрузить модуль; после этого он `active`. Без подтверждения → `409`, при опасном импорте/ошибке → `422 MODULE_REJECTED`. Подробности — в [field-modules.md](field-modules.md#изоляция-allowlist-и-доверие).

### Настройки — `api/settings.py` (префикс `/api/settings`)
- `GET /api/settings`, `PUT /api/settings` — `auto_mode` и `locale` проекта (`{"auto_mode", "locale", "locales", "core_version", "api_version"}`); локаль из `CRM_LOCALES` (`ru`, `en`).

## Примеры

Создать запись (JWT):

```bash
curl -s -X POST http://localhost:8000/api/collections/<slug>/records \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '<тело записи по схеме коллекции>'
```

Тот же запрос от агента — вместо Bearer передаётся `-H "X-CRM-Agent-Key: $CRM_MCP_API_KEY"`.

> Тело записи проверяет `services/records.py::validate_payload` по полям коллекции: неизвестные поля отклоняются, ограничения `unique`/`default`/`computed`/`required`/`max_length` применяются ядром, значения нормализуются модулями полей. Точные поля — из `GET /api/collections/{slug}`.
