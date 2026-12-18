# Архитектура crm-agent

Состав сервисов, потоки данных и эксплуатация. Детали API — в [docs/api.md](docs/api.md), MCP — в [docs/mcp-tools.md](docs/mcp-tools.md), резервное копирование — в [docs/backup.md](docs/backup.md).

## Сервисы

Стек разворачивается из [docker-compose.yml](docker-compose.yml); образы собираются из [Dockerfile](Dockerfile) (multi-stage, пользователь `crm`, uid/gid 1000).

| Сервис | Цель сборки | Команда | Назначение |
|---|---|---|---|
| `migrate` | `backend` | `alembic upgrade head` | применяет миграции БД, завершается с кодом 0, не перезапускается (`restart: "no"`) |
| `bootstrap` | `backend` | `crm init` | после `migrate`: миграции, загрузка модулей полей, суперадминистратор из ENV, синхронизация реестра модулей |
| `api` | `backend` | `uvicorn crm_core.main:app --host 0.0.0.0 --port 8000` | FastAPI-ядро: REST API, загрузка модулей полей, создание суперадминистратора, опциональный планировщик бэкапов; `EXPOSE 8000`, healthcheck на `/health` |
| `mcp` | `mcp` | `crm-mcp serve` | MCP-сервер агента: HTTP-транспорт `/mcp`, `/health`; обращается к ядру по `CRM_CORE_URL`; `EXPOSE 8765` |
| `web` | `web` | nginx | статика SPA и прокси `/api` на `http://api:8000` ([frontend/nginx.conf](frontend/nginx.conf)); `EXPOSE 80` |

## Потоки данных

- Браузер → Traefik (`CRM_DOMAIN`) → `web`: статика SPA; запросы `/api` nginx проксирует в `api:8000`. Пользователь аутентифицируется JWT (`Authorization: Bearer`).
- Агент → Traefik (`CRM_MCP_DOMAIN`) → `mcp:8765` `/mcp` с ключом `X-CRM-Agent-Key` или `Authorization: Bearer` → `CoreClient` ядра (`CRM_CORE_URL`, в compose `http://api:8000`) с заголовком `X-CRM-Agent-Key` → `api`. Ключ агента — scoped `ApiKey` (хэш в БД, `scopes`, срок, отзыв); legacy-ключ из `CRM_MCP_API_KEY` создаётся при `crm init`/старте с явными scopes, не суперадминистратор. Бизнес-логики в MCP-сервере нет.
- `api` → `AppContext` (`Settings`, SQLAlchemy engine, реестр модулей полей и включённые `ModuleSpec` приложения) → БД по `DATABASE_URL`; модули полей читаются из `CRM_FIELD_MODULES_DIR`. Роутеры и фоновые задачи подключаются из реестра модулей приложения (`backend/crm_core/modules_registry.py`, `backend/crm_core/app_modules.py`); состав задаёт `CRM_ENABLED_MODULES` (`backend/crm_core/config.py`), выключенный модуль не регистрирует маршруты. Доменный слой CRM живёт в `backend/crm_domain/` и подключается модулями `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, `crm_attachments`, `crm_import_export`, `crm_dedup`, `crm_webhooks`, `crm_automations`, `crm_reports` (`backend/crm_domain/domain_modules.py`); описание — в [docs/crm-domain.md](docs/crm-domain.md). События домена пишутся в outbox `crm_events` в той же транзакции (`backend/crm_domain/events.py`, `backend/crm_domain/webhooks/service.py`); вебхуки, автоматизации и импорт выполняются обработчиками очереди `crm.webhook.deliver`, `crm.automation.run`, `crm.import.process`. Вложения хранятся в локальном каталоге `CRM_ATTACHMENTS_DIR` (`/attachments` в compose, том `crm_attachments`).
- Планировщик бэкапов живёт в `lifespan` ядра при `CRM_BACKUP_SCHEDULER_ENABLED=true` (фабрика `background_tasks` модуля `backups`) и вызывает `services/backup.py::create_backup` (см. [docs/backup.md](docs/backup.md)); обработчик фоновых миграций — фабрика модуля `migrations` при `CRM_MIGRATION_WORKER_ENABLED=true`; воркер фоновой очереди задач — фабрика модуля `task_queue` при `CRM_TASK_QUEUE_WORKER_ENABLED=true`, обработчики видов задач регистрируются через `ModuleSpec.job_handlers` (напоминания задач — модуль `crm_tasks`).
- Логи ядра пишутся structlog в stdout/stderr (JSON по умолчанию), MCP-сервер пишет через `logging` на уровне `INFO`.

## База данных и миграции

- SQLAlchemy 2.0, асинхронные сессии: `AsyncEngine`/`AsyncSession` (`backend/crm_core/db.py`, `backend/crm_core/context.py`), роутеры и сервисы — `async def`; драйверы PostgreSQL — `postgresql+asyncpg`, SQLite — `sqlite+aiosqlite`; `psycopg` остаётся для Alembic и веток `pg_dump`/`pg_restore`. `DATABASE_URL` задаётся один в синхронной форме (`postgresql+psycopg://…`, `postgresql://…` или `sqlite:///…`) и внутри `db.py` нормализуется в async-драйвер (`to_async_url`); для Alembic и бэкапов — `to_sync_url`. Связи загружаются selectin-загрузкой, без ленивых запросов. Метаданные — таблицы `collections`, `fields`, `collection_versions`, `menu_items`, `settings`, `drafts`, `users`, `collection_permissions` (права на коллекцию, поля `field_*` и `row_rules`), `roles`, `user_roles`, `api_keys`, `auth_sessions`, `refresh_tokens`, `password_reset_tokens`, `audit_log`, `module_registrations` (с `sha256`), `module_trusts`, `data_snapshots`, `migration_jobs`, `views` (представления коллекций, tenant-aware); доменные таблицы — `crm_companies`, `crm_contacts`, `crm_pipelines`, `crm_stages`, `crm_deals`, `crm_deal_stage_history`, `crm_tasks`, `crm_reminders`, `crm_activities`, `crm_comments`, `crm_mentions`, `crm_notifications`, `crm_jobs`, `crm_attachments`, `crm_import_jobs`, `crm_merge_history`, `crm_events`, `crm_webhook_subscriptions`, `crm_webhook_deliveries`, `crm_automations`, `crm_automation_runs` (модели в `backend/crm_domain/*/models.py`); каталоги сообщений i18n — `backend/crm_core/i18n/ru.json` и `backend/crm_core/i18n/en.json`; записи — `records` с JSON-полем `data` (на PostgreSQL — `JSONB`), `schema_version`, `deleted_at`, `deleted_by`; на PostgreSQL у `records` есть generated-колонка `search_tsv` (`tsvector`) с GIN-индексом `ix_records_search_tsv`; история версий записей — `record_versions` (до/после, версия, операция, автор, время). Черновики хранят `base_versions` по целевым коллекциям; пункты меню уникальны по `(parent_id, label)` и метке корня. Модели — `backend/crm_core/models.py`.
- Мультитенантность: таблица `tenants` (тенант по умолчанию `default`, id `1`) и обязательный `tenant_id` (NOT NULL, FK, индекс) во всех доменных таблицах, миграция `0011_tenancy`; уникальные ключи коллекций, пользователей, меню, ролей, ключей, черновиков и версий составные с `tenant_id`. Запросы сервисов фильтруются по тенанту текущего principal в `backend/crm_core/tenancy.py` (ORM-события `do_orm_execute`/`before_flush` по `session.info`); пользователь и ключ агента принадлежат тенанту, платформенный суперадминистратор выбирает тенант заголовком `X-Tenant`, обычные — только свой. PostgreSQL RLS не используется: изоляция на уровне приложения, прямые SQL-запросы обязаны учитывать `tenant_id` вручную. Создание/список тенантов — `crm tenants create|list` и `/api/tenants` (`backend/crm_core/api/tenants.py`, `backend/crm_core/services/tenants.py`).
- По умолчанию PostgreSQL: `DATABASE_URL` равен `postgresql+psycopg://crm:crm@localhost:5432/crm`. SQLite остаётся диалектом для dev и быстрых тестов и включается только явным URL; относительный путь SQLite разрешается относительно `backend/` (`normalize_database_url`).
- Миграции — Alembic (`backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/`): `0001_core_initial`, `0002_destructive_snapshots`, `0003_record_schema_version`, `0004_menu_integrity`, `0005_relations_soft_delete`, `0006_background_migrations`, `0007_search_tsv`, `0008_scoped_keys_roles_fields`, `0009_module_trust`, `0010_auth_lifecycle`, `0011_tenancy`, `0012_audit_triggers`, `0013_idempotency`, `0014_crm_contacts`, `0015_crm_pipelines`, `0016_crm_deals`, `0017_crm_tasks`, `0018_crm_timeline`, `0019_task_queue`, `0020_crm_attachments`, `0021_crm_import_export`, `0022_crm_dedup`, `0023_crm_webhooks`, `0024_crm_automations`, `0025_user_locale`, `0026_views` (head); `env.py` остаётся синхронным и берёт `DATABASE_URL` из окружения, затем из настроек. Миграция `0007_search_tsv` диалектно-условная: на PostgreSQL добавляет generated-колонку `search_tsv` (`to_tsvector` от значений `data` с конфигурацией из `CRM_SEARCH_CONFIG`, `russian` или `simple`) и GIN-индекс, на SQLite пропускается. Записи переводятся на актуальную версию схемы при применении черновика или командой `crm records migrate [--collection slug]` (`services/records.py::migrate_records`). Поля с `config.indexed=true` получают индексы по JSON-ключу (`services/record_indexes.py`): на PostgreSQL — выражение `(data->>'key')` с приведением к `NUMERIC` для числовых полей, на SQLite — `json_extract`; индексы синхронизируются при применении черновика и показываются в preview. Большие коллекции при смене схемы мигрируют фоновой задачей `MigrationJob` батчами (`services/migrations.py`, `CRM_MIGRATION_INLINE_LIMIT`, `CRM_MIGRATION_BATCH_SIZE`, `CRM_MIGRATION_WORKER_ENABLED`); статус — `GET /api/migrations`, `crm migrations list|run`, MCP `list_migrations`. Запросы списков используют курсорную пагинацию (`cursor`, `next_cursor`), фильтры и сортировка — whitelist полей схемы и служебных `id`/`created_at`/`updated_at`, `LIKE`/`ILIKE` экранируют `%`, `_`, `\`; поиск `q` на PostgreSQL использует `search_tsv @@ websearch_to_tsquery` с конфигурацией `CRM_SEARCH_CONFIG`, на SQLite — `LIKE` без учёта регистра; агрегации — `GET /api/collections/{slug}/aggregate` и MCP `aggregate_records`. Связи (`ref`, `ref_many`, `lookup`, `rollup`) резолвятся пакетно в `backend/crm_core/services/relations.py`; правила `on_delete`, мягкое удаление, корзина, версии записей и аудит с diff — в `backend/crm_core/services/records.py` и `backend/crm_core/services/record_versions.py`. Безопасность: scoped-ключи и проверка scope в `backend/crm_core/api/deps.py`/`services/access.py`, роли/права на поля/row-level в `backend/crm_core/services/access.py` и `backend/crm_core/services/roles.py`, refresh/отзыв/сброс пароля в `backend/crm_core/services/auth.py`, изоляция модулей (allowlist, AST, ограниченный `__builtins__`, `ModuleTrust`) в `backend/crm_core/fields/registry.py` и `backend/crm_core/services/modules.py`.
- HTTP-безопасность (`backend/crm_core/http_security.py`, подключение в `backend/crm_core/main.py`): rate limit по IP и субъекту с отдельными лимитами для входа/refresh/сброса (`429 RATE_LIMITED` с `Retry-After`, in-memory `InMemoryRateLimiter` за протоколом `RateLimiter`), CORS из `CRM_CORS_ORIGINS` без `*` при credentials, security-заголовки и HSTS по `CRM_HSTS_ENABLED`, лимит тела `CRM_MAX_BODY_BYTES` (`413 PAYLOAD_TOO_LARGE`), доверие `X-Forwarded-For` только от `CRM_TRUSTED_PROXIES`, очистка `X-Request-ID`/`X-Trace-ID`. Аудит дополнительно защищён триггерами БД (`0012_audit_triggers`: PostgreSQL — `UPDATE`/`DELETE`/`TRUNCATE`, SQLite — `BEFORE UPDATE`/`DELETE` с `RAISE(ABORT)`). Тесты: `backend/tests/test_tenancy.py`, `backend/tests/test_http_security.py`, `backend/tests/test_audit_trigger.py`, `backend/tests/test_injections.py`, `mcp_server/tests/test_injections.py`.
- При старте `api` создаёт/проверяет суперадминистратора и синхронизирует реестр модулей; если схема не создана, приложение завершается с сообщением выполнить `crm init` или `alembic upgrade head`. `bootstrap` и `migrate` в compose закрывают этот порядок.
- Интеграционные тесты PostgreSQL — `backend/tests/test_search_pg.py`, `backend/tests/test_pg_integration.py` и сценарий бэкапа в `backend/tests/test_backup.py` (маркер `pg`); фикстура `pg_url` из `backend/tests/conftest.py` создаёт отдельную БД в `CRM_TEST_DATABASE_URL`.
- `GET /ready` проверяет `SELECT 1` и совпадение текущей ревизии Alembic с head.

## Переменные окружения

Читаются из окружения и `.env` в корне репозитория (`backend/crm_core/config.py::Settings`, `ENV_FILE = REPO_ROOT/.env`). Секреты — `SecretStr`.

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `DATABASE_URL` | строка подключения SQLAlchemy | `postgresql+psycopg://crm:crm@localhost:5432/crm` |
| `CRM_SECRET_KEY` | ключ подписи JWT ядра | обязательна |
| `CRM_SUPERADMIN_EMAIL` | email суперадминистратора, создаётся при старте | обязательна |
| `CRM_SUPERADMIN_PASSWORD` | пароль суперадминистратора | обязательна |
| `CRM_MCP_API_KEY` | ключ агента для заголовка `X-CRM-Agent-Key`; им же ходит MCP-сервер; при `crm init`/старте превращается в legacy-запись `ApiKey` с явными scopes (не суперадминистратор) | обязательна |
| `CRM_AUTO_MODE` | автоприменение безопасных аддитивных черновиков | `false` |
| `CRM_MIGRATION_INLINE_LIMIT` | порог записей для синхронной миграции при применении черновика | `1000` |
| `CRM_MIGRATION_BATCH_SIZE` | размер пакета фоновой миграции записей | `200` |
| `CRM_MIGRATION_WORKER_ENABLED` | обработчик фоновых миграций в `lifespan` ядра | `true` |
| `CRM_SEARCH_CONFIG` | конфигурация полнотекстового поиска PostgreSQL (`russian` или `simple`); значение фиксируется в generated-колонке `search_tsv` миграцией `0007_search_tsv` | `russian` |
| `CRM_FIELD_MODULES_DIR` | каталог модулей полей; относительный путь — от `backend/` | `../field_modules` |
| `CRM_FIELD_MODULES_ALLOWLIST` | разрешённые корневые каталоги модулей полей через запятую; пусто — только `CRM_FIELD_MODULES_DIR` | пусто |
| `CRM_ENABLED_MODULES` | включённые модули приложения через запятую (`core`, `auth`, `keys`, `tenants`, `schema`, `records`, `modules`, `audit`, `backups`, `migrations`, `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, `crm_attachments`, `crm_import_export`, `crm_dedup`, `crm_webhooks`, `crm_automations`, `crm_reports`); зависимости подключаются автоматически, выключенный модуль не даёт маршрутов | все встроенные |
| `CRM_BULK_MAX_RECORDS` | лимит записей в одной bulk-операции; прежнее имя `CRM_MCP_BULK_LIMIT` принимается как алиас | `100` |
| `CRM_ATTACHMENTS_DIR` | каталог локального хранилища вложений; относительный путь — от `backend/` | `../attachments` |
| `CRM_ATTACHMENT_MAX_BYTES` | максимальный размер вложения, байт | `10485760` |
| `CRM_ATTACHMENT_LINK_TTL_SECONDS` | срок жизни подписанной ссылки на вложение, секунды | `300` |
| `CRM_IMPORT_MAX_BYTES` | максимальный размер файла импорта, байт | `2000000` |
| `CRM_IMPORT_MAX_ROWS` | максимальное число строк импорта | `5000` |
| `CRM_IMPORT_INLINE_LIMIT` | строк импорта синхронно; больше — через очередь | `200` |
| `CRM_EXPORT_MAX_ROWS` | максимальное число строк экспорта | `10000` |
| `CRM_WEBHOOK_ALLOW_PRIVATE` | разрешить вебхуки на приватные/loopback адреса (dev/тесты) | `false` |
| `CRM_WEBHOOK_TIMEOUT_SECONDS` | таймаут доставки вебхука, секунды | `5.0` |
| `CRM_WEBHOOK_MAX_RESPONSE_BYTES` | лимит читаемого ответа вебхука, байт | `65536` |
| `CRM_AUTOMATION_MAX_DEPTH` | максимальная глубина цепочки автоматизаций | `3` |
| `CRM_DEFAULT_LOCALE` | язык сообщений по умолчанию | `ru` |
| `CRM_LOCALES` | поддерживаемые локали через запятую | `ru,en` |
| `CRM_TOKEN_TTL_SECONDS` | срок жизни access JWT, секунды | `900` (15 мин) |
| `CRM_REFRESH_TOKEN_TTL_SECONDS` | срок жизни refresh-токена, секунды | `2592000` (30 дней) |
| `CRM_PASSWORD_RESET_TTL_SECONDS` | срок жизни одноразового токена сброса пароля, секунды | `3600` |
| `CRM_PASSWORD_MIN_LENGTH` | минимальная длина пароля | `8` |
| `CRM_LOGIN_MAX_ATTEMPTS` | число неудачных попыток входа до блокировки | `5` |
| `CRM_LOGIN_LOCKOUT_SECONDS` | длительность блокировки входа, секунды | `900` |
| `CRM_CORS_ORIGINS` | разрешённые источники CORS через запятую; `*` не действует при credentials | пусто |
| `CRM_TRUSTED_PROXIES` | доверенные IP/сети/имена прокси через запятую для `X-Forwarded-For` | пусто |
| `CRM_HSTS_ENABLED` | отдавать `Strict-Transport-Security` | `false` |
| `CRM_MAX_BODY_BYTES` | максимальный размер тела запроса, байт | `1048576` |
| `CRM_RATE_LIMIT_ENABLED` | применять rate limit | `true` |
| `CRM_RATE_LIMIT_WINDOW_SECONDS` | окно rate limit, секунды | `60` |
| `CRM_RATE_LIMIT_IP_REQUESTS` | запросов с одного IP за окно | `600` |
| `CRM_RATE_LIMIT_SUBJECT_REQUESTS` | запросов по ключу/пользователю за окно | `600` |
| `CRM_RATE_LIMIT_LOGIN_REQUESTS` | запросов входа/refresh с одного IP за окно | `30` |
| `CRM_RATE_LIMIT_RESET_REQUESTS` | запросов сброса пароля с одного IP за окно | `20` |
| `CRM_LOG_LEVEL` | уровень логирования ядра | `INFO` |
| `CRM_LOG_JSON` | JSON-логи (`false` — консольный рендер) | `true` |
| `CRM_LOG_STREAM` | поток логов: `stdout` или `stderr` | `stdout` |
| `CRM_BACKUP_DIR` | каталог резервных копий; относительный путь — от `backend/` | `../backups` |
| `CRM_BACKUP_KEEP` | сколько последних копий хранить при ротации (≥ 1) | `7` |
| `CRM_BACKUP_ENCRYPTION_KEY` | ключ Fernet для шифрования копий; пусто — без шифрования | не задана |
| `CRM_BACKUP_SCHEDULE_CRON` | расписание бэкапов, 5 полей cron, время UTC | `0 3 * * *` |
| `CRM_BACKUP_SCHEDULER_ENABLED` | запускать фоновый планировщик бэкапов в `lifespan` ядра | `false` |
| `CRM_TASK_QUEUE_WORKER_ENABLED` | запускать воркер фоновой очереди задач в `lifespan` ядра | `true` |
| `CRM_TASK_QUEUE_POLL_SECONDS` | пауза между опросами очереди, секунды | `1.0` |
| `CRM_TASK_QUEUE_LOCK_SECONDS` | срок блокировки задачи воркером, секунды | `300` |
| `CRM_TASK_QUEUE_RETRY_BASE_SECONDS` | базовая задержка экспоненциального ретрая, секунды | `5` |
| `CRM_TASK_QUEUE_MAX_ATTEMPTS` | число попыток выполнения задачи по умолчанию | `3` |

Переменные MCP-сервера (`mcp_server/crm_mcp/config.py`):

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `CRM_MCP_API_KEY` | ключ агента; сервер не стартует без него | обязательна |
| `CRM_CORE_URL` | адрес ядра | `http://127.0.0.1:8000` |
| `CRM_MCP_MODE` | режим сервисного слоя: `http` (ядро по `CRM_CORE_URL`) или `embedded` (сервисы `crm_core` в процессе) | `http` |
| `CRM_MCP_DISABLED_MODULES` | выключенные модули MCP-инструментов через запятую; их инструменты скрыты из `tools/list` и `capabilities` | пусто |
| `CRM_MCP_HOST` | хост HTTP-сервера | `127.0.0.1` |
| `CRM_MCP_PORT` | порт HTTP-сервера | `8765` |
| `CRM_TENANT` | необязательный слаг тенанта для заголовка `X-Tenant` к ядру | пусто |
| `CRM_SKILL_DIST_DIR` | корень сборки skill-пакета; относительный путь — от корня репозитория | `dist/skill` в корне репозитория |
| `CRM_SKILL_AUTOBUILD` | best-effort пересборка skill-пакета при `crm-mcp serve` | `true` |

Только для [docker-compose.yml](docker-compose.yml): `CRM_DOMAIN` (хост веб-интерфейса), `CRM_MCP_DOMAIN` (хост MCP-сервера) — подставляются в правила Traefik и обязательны при разборе compose.

## Логирование и трассировка

- `configure_logging` (`backend/crm_core/logging.py`) настраивает structlog поверх стандартного `logging`: `CRM_LOG_LEVEL`, `CRM_LOG_JSON` (JSON-рендер с `ensure_ascii=False` или консольный), `CRM_LOG_STREAM` (`stdout`/`stderr`). Uvicorn-логгеры наследуют формат.
- Секреты маскируются: значения `CRM_SECRET_KEY`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`, `CRM_BACKUP_ENCRYPTION_KEY` заменяются на `***` в строках; поля с ключами `password`, `secret`, `token`, `api_key`, `apikey`, `authorization`, `cookie`, `credential` — целиком; маскируются вложенные словари, списки, кортежи и исключения.
- Middleware (`backend/crm_core/main.py::_register_request_context`) берёт `X-Request-ID` и `X-Trace-ID` из запроса или генерирует `uuid4().hex`, кладёт их в `request.state` и `contextvars`. Оба заголовка возвращаются в ответе.
- На каждый запрос пишется событие `request_completed` с `method`, `path`, `status`, `duration_ms`, `request_id`, `trace_id`. Необработанное исключение пишется как `unhandled_request_error` с traceback и превращается в `500` с кодом `internal_error` без деталей и traceback.
- Ошибки API — `{"error": {"code", "message", "details", "trace_id"}}` (`backend/crm_core/errors.py::error_body`); `trace_id` совпадает с заголовком `X-Trace-ID`.

## Проверка состояния

| Кто | Эндпоинт | Ответ |
|---|---|---|
| Ядро | `GET /health` | `200 {"status": "ok"}`; БД не проверяется |
| Ядро | `GET /ready` | `SELECT 1` и `current == head` Alembic: `200 {"status": "ready"}`; иначе `503` с ошибкой `not_ready` (детали `{}` при недоступной БД или `{"current", "head"}` при отставании миграций) |
| MCP | `GET /health` (без ключа) | `200 {"status": "ok", "server": {...}, "core": {...}}`, если ядро доступно и версия в `supported_core`; иначе `503 {"status": "degraded"}` |
| Docker | `HEALTHCHECK` образа `backend` | `GET http://127.0.0.1:8000/health` каждые 30 с |

## Бэкапы

Сервис — `backend/crm_core/services/backup.py`; каталог `CRM_BACKUP_DIR`, хранение и ротация по `CRM_BACKUP_KEEP`, шифрование Fernet по `CRM_BACKUP_ENCRYPTION_KEY`. Расписание в UTC (`CRM_BACKUP_SCHEDULE_CRON`) работает только при `CRM_BACKUP_SCHEDULER_ENABLED=true`. В образе `backend` установлен `postgresql-client` (PostgreSQL 17.12); в compose том `crm_backups` смонтирован в `/backups` сервиса `api`, куда указывает `CRM_BACKUP_DIR=/backups`. Доступны CLI `crm backup ...`, REST `/api/backups` и MCP-инструменты `backup_create`, `backup_list`, `backup_verify`, `backup_restore`. Полное описание — в [docs/backup.md](docs/backup.md).

## Деплой

- Compose-стек для Dokploy: внешняя сеть `dokploy-network`, ни одного `ports` — наружу только `expose` и метки Traefik (`traefik.enable`, `traefik.docker.network: dokploy-network`, `entrypoints: websecure`, `tls.certresolver: letsencrypt`).
- Метки Traefik есть у `web` (`CRM_DOMAIN`, порт 80) и `mcp` (`CRM_MCP_DOMAIN`, порт 8765). У `api` меток нет: он доступен только внутри сети через `web` (`/api`) и `mcp`.
- Порядок запуска: `migrate` → `bootstrap` (`depends_on: service_completed_successfully`) → `api` (зависит от обоих) → `mcp` и `web` (`api: service_started`; `mcp` также от завершённого `bootstrap`).
- `migrate`, `bootstrap`, `api` получают общий набор переменных (`DATABASE_URL`, `CRM_SECRET_KEY`, `CRM_SUPERADMIN_EMAIL`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`, `CRM_AUTO_MODE`, `CRM_FIELD_MODULES_DIR`, `CRM_FIELD_MODULES_ALLOWLIST`, `CRM_TOKEN_TTL_SECONDS`, `CRM_REFRESH_TOKEN_TTL_SECONDS`, `CRM_PASSWORD_RESET_TTL_SECONDS`, `CRM_PASSWORD_MIN_LENGTH`, `CRM_LOGIN_MAX_ATTEMPTS`, `CRM_LOGIN_LOCKOUT_SECONDS`, `CRM_ATTACHMENTS_DIR`); `CRM_FIELD_MODULES_DIR` в контейнере — `/app/field_modules`; `api` дополнительно получает `CRM_BACKUP_DIR=/backups` и `CRM_ATTACHMENTS_DIR=/attachments`.
- PostgreSQL в стек не входит: `DATABASE_URL` указывает на внешний сервер. Тома `crm_data` (`/data` в `api` и `mcp`, там же `/data/skill` для skill-пакета), `crm_backups` (`/backups` в `api`) и `crm_attachments` (`/attachments` в `api`, доступен пользователю `crm` uid 1000) переживают редеплой. Копии пишутся только в локальный каталог, внешняя выгрузка — задача оператора (rsync/s3 по тому).
- В `.env` для compose обязательны `DATABASE_URL`, `CRM_SECRET_KEY`, `CRM_SUPERADMIN_EMAIL`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`, `CRM_DOMAIN`, `CRM_MCP_DOMAIN`. Развёртывание и ручной порядок запуска — в [docs/deployment.md](docs/deployment.md).

## CI

`.github/workflows/ci.yml` содержит джобы:

- `backend`: шаг `python scripts/check_docs.py` (из корня репозитория), `uv lock --check`, `uv sync --frozen`, `ruff check .`, `mypy crm_core crm_domain`, `pytest` на SQLite (включая тесты инъекций);
- `backend-pg`: PostgreSQL 16 сервис, `uv lock --check`, `uv sync --frozen`, установка `postgresql-client` и `pytest -m pg` на PostgreSQL с `CRM_TEST_DATABASE_URL=postgresql+psycopg://...` (поиск `search_tsv`, интеграционные сценарии и бэкап);
- `mcp`: `uv lock --check`, `uv sync --frozen`, `ruff check .`, `mypy`, `pytest` (включая тесты инъекций);
- `frontend`: `pnpm install --frozen-lockfile`, `pnpm typecheck`, `pnpm lint`, `pnpm vitest --run`, `pnpm build`;
- `frontend-e2e`: `pnpm install --frozen-lockfile`, `uv sync --frozen`, `playwright install --with-deps chromium`, `pnpm e2e`;
- `docker`: сборка целей `backend`, `mcp`, `web` с кэшем в GHA;
- `compose`: `docker compose config --quiet` с тестовыми переменными.

Проверка документации (`scripts/check_docs.py`) сверяет наличие корневых документов, заголовок README, ссылки между markdown-файлами и существование путей из `STRUCTURE.md` и `MAP.md`.
