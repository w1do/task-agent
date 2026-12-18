# Деплой

Инструкция для развёртывания на чистом сервере и в Docker/compose. Описывает только то, что есть в репозитории; полный состав сервисов и переменных — в [ARCHITECTURE.md](../ARCHITECTURE.md), подробности поведения — в [architecture.md](architecture.md), [mcp-tools.md](mcp-tools.md) и [skill-package.md](skill-package.md).

## Требования

| Компонент | Версия / примечание |
|---|---|
| Python | 3.12 (`backend/`, `mcp_server/`) |
| [uv](https://docs.astral.sh/uv/) | менеджер зависимостей и запуска команд `uv run` |
| pnpm | сборка фронтенда (`frontend/`) |
| БД | PostgreSQL по умолчанию; SQLite — только для dev и тестов через явный `DATABASE_URL` (см. ниже) |

## Переменные окружения

Файл `.env` кладётся в корень репозитория (`ENV_FILE = REPO_ROOT/.env`). Шаблон — `.env.example`; копируйте его и заполняйте значения. Значения секретов в документации не приводятся.

| Переменная | Назначение |
|---|---|
| `DATABASE_URL` | строка подключения SQLAlchemy; по умолчанию `postgresql+psycopg://crm:crm@localhost:5432/crm`; SQLite для dev/тестов задаётся явно, например `sqlite:///dev.db` (относительный путь — от `backend/`) |
| `CRM_SECRET_KEY` | ключ подписи JWT ядра; обязателен |
| `CRM_SUPERADMIN_EMAIL` | email суперадминистратора, создаётся при первом запуске; обязателен |
| `CRM_SUPERADMIN_PASSWORD` | пароль суперадминистратора; обязателен |
| `CRM_MCP_API_KEY` | ключ агента (заголовок `X-CRM-Agent-Key`); обязателен, в т.ч. для MCP-сервера; при `crm init`/старте становится legacy-ключом `ApiKey` с явными scopes (`admin:*`, записи, схема, аудит) |
| `CRM_AUTO_MODE` | `true`/`false`: автоприменение безопасных аддитивных черновиков; по умолчанию `false` |
| `CRM_MIGRATION_INLINE_LIMIT` | сколько записей коллекции мигрировать сразу в применении черновика; больше — уходит в фоновую задачу; по умолчанию `1000` |
| `CRM_MIGRATION_BATCH_SIZE` | размер пакета фоновой миграции записей; по умолчанию `200` |
| `CRM_MIGRATION_WORKER_ENABLED` | запускать обработчик фоновых миграций в `lifespan` ядра; по умолчанию `true` |
| `CRM_TASK_QUEUE_WORKER_ENABLED` | запускать воркер фоновой очереди задач в `lifespan` ядра; по умолчанию `true` |
| `CRM_TASK_QUEUE_POLL_SECONDS` | пауза между опросами очереди задач, секунды; по умолчанию `1.0` |
| `CRM_TASK_QUEUE_LOCK_SECONDS` | срок блокировки задачи воркером, секунды; по умолчанию `300` |
| `CRM_TASK_QUEUE_RETRY_BASE_SECONDS` | базовая задержка экспоненциального ретрая задач, секунды; по умолчанию `5` |
| `CRM_TASK_QUEUE_MAX_ATTEMPTS` | число попыток выполнения задачи по умолчанию; по умолчанию `3` |
| `CRM_SEARCH_CONFIG` | конфигурация полнотекстового поиска PostgreSQL (`russian` или `simple`); фиксируется в generated-колонке `search_tsv` миграцией `0007_search_tsv`; по умолчанию `russian` |
| `CRM_FIELD_MODULES_DIR` | каталог модулей полей; по умолчанию `../field_modules` (относительно `backend/`) |
| `CRM_FIELD_MODULES_ALLOWLIST` | разрешённые корневые каталоги модулей полей через запятую; пусто — только `CRM_FIELD_MODULES_DIR`; модули вне allowlist отклоняются |
| `CRM_ENABLED_MODULES` | включённые модули приложения через запятую; по умолчанию все встроенные, зависимости подключаются транзитивно |
| `CRM_BULK_MAX_RECORDS` | лимит записей в одной bulk-операции; по умолчанию `100`; прежнее имя `CRM_MCP_BULK_LIMIT` принимается как алиас |
| `CRM_TOKEN_TTL_SECONDS` | срок жизни access JWT в секундах; по умолчанию `900` |
| `CRM_REFRESH_TOKEN_TTL_SECONDS` | срок жизни refresh-токена в секундах; по умолчанию `2592000` |
| `CRM_PASSWORD_RESET_TTL_SECONDS` | срок жизни одноразового токена сброса пароля; по умолчанию `3600` |
| `CRM_PASSWORD_MIN_LENGTH` | минимальная длина пароля; по умолчанию `8` |
| `CRM_LOGIN_MAX_ATTEMPTS` | число неудачных попыток входа до блокировки; по умолчанию `5` |
| `CRM_LOGIN_LOCKOUT_SECONDS` | длительность блокировки входа в секундах; по умолчанию `900` |
| `CRM_CORS_ORIGINS` | разрешённые источники CORS через запятую; `*` при credentials не выдаётся; пусто — CORS запрещён |
| `CRM_TRUSTED_PROXIES` | доверенные IP/сети/имена прокси через запятую; только от них принимается `X-Forwarded-For` |
| `CRM_HSTS_ENABLED` | `true` — отдавать `Strict-Transport-Security` (включайте на HTTPS-проде); по умолчанию `false` |
| `CRM_MAX_BODY_BYTES` | максимальный размер тела HTTP-запроса в байтах; по умолчанию `1048576` |
| `CRM_RATE_LIMIT_ENABLED` | применять rate limit; по умолчанию `true` |
| `CRM_RATE_LIMIT_WINDOW_SECONDS` | окно rate limit в секундах; по умолчанию `60` |
| `CRM_RATE_LIMIT_IP_REQUESTS` | запросов с одного IP за окно; по умолчанию `600` |
| `CRM_RATE_LIMIT_SUBJECT_REQUESTS` | запросов по ключу агента/пользователю за окно; по умолчанию `600` |
| `CRM_RATE_LIMIT_LOGIN_REQUESTS` | запросов входа и refresh с одного IP за окно; по умолчанию `30` |
| `CRM_RATE_LIMIT_RESET_REQUESTS` | запросов сброса пароля с одного IP за окно; по умолчанию `20` |
| `CRM_LOG_LEVEL` | уровень логирования ядра; по умолчанию `INFO` |
| `CRM_LOG_JSON` | JSON-логи ядра; по умолчанию `true`, `false` — консольный рендер |
| `CRM_LOG_STREAM` | поток логов ядра: `stdout` (по умолчанию) или `stderr` |
| `CRM_BACKUP_DIR` | каталог резервных копий; по умолчанию `../backups` относительно `backend/`; в compose у `api` — `/backups` |
| `CRM_BACKUP_KEEP` | сколько последних копий хранить; по умолчанию `7`, минимум `1` |
| `CRM_BACKUP_ENCRYPTION_KEY` | ключ Fernet для шифрования копий; не задан — без шифрования |
| `CRM_BACKUP_SCHEDULE_CRON` | расписание копий, 5 полей cron в UTC; по умолчанию `0 3 * * *` |
| `CRM_BACKUP_SCHEDULER_ENABLED` | фоновый планировщик копий в `lifespan` ядра; по умолчанию `false` |
| `CRM_CORE_URL` | адрес ядра для MCP-сервера; в `.env.example` — `http://127.0.0.1:8000` |
| `CRM_MCP_HOST` | хост MCP-сервера; в `.env.example` — `127.0.0.1` |
| `CRM_MCP_PORT` | порт MCP-сервера; в `.env.example` — `8765` |
| `CRM_MCP_MODE` | режим сервисного слоя MCP: `http` (ядро по `CRM_CORE_URL`) или `embedded` (сервисы `crm_core` в процессе); по умолчанию `http` |
| `CRM_MCP_DISABLED_MODULES` | выключенные модули MCP-инструментов через запятую; их инструменты скрыты из `tools/list` и `capabilities` |
| `CRM_TENANT` | слаг тенанта для заголовка `X-Tenant` к ядру; пусто — тенант, к которому привязан ключ агента |
| `CRM_SKILL_DIST_DIR` | корень сборки skill-пакета; пакет пишется в `<dir>/crm-agent`; относительный путь — от корня репозитория; по умолчанию `<repo>/dist/skill`; пустое значение = по умолчанию; в `.env.example` закомментирована |
| `CRM_SKILL_AUTOBUILD` | `0`/`false`/`no`/`off` отключают best-effort пересборку пакета при старте `crm-mcp serve`; по умолчанию `1`; в `.env.example` закомментирована |
| `CRM_ATTACHMENTS_DIR` | каталог локального хранилища вложений; по умолчанию `../attachments` от `backend/`; в compose у `api` — `/attachments` |
| `CRM_ATTACHMENT_MAX_BYTES`, `CRM_ATTACHMENT_LINK_TTL_SECONDS` | лимит размера вложения и срок жизни подписанной ссылки (по умолчанию `10485760` байт и `300` секунд) |
| `CRM_IMPORT_MAX_BYTES`, `CRM_IMPORT_MAX_ROWS`, `CRM_IMPORT_INLINE_LIMIT`, `CRM_EXPORT_MAX_ROWS` | лимиты импорта/экспорта: размер файла, число строк, порог очереди, лимит экспорта |
| `CRM_WEBHOOK_ALLOW_PRIVATE`, `CRM_WEBHOOK_TIMEOUT_SECONDS`, `CRM_WEBHOOK_MAX_RESPONSE_BYTES` | SSRF-политика вебхуков (по умолчанию приватные адреса запрещены), таймаут и лимит ответа |
| `CRM_AUTOMATION_MAX_DEPTH` | максимальная глубина цепочки автоматизаций; по умолчанию `3` |
| `CRM_DEFAULT_LOCALE`, `CRM_LOCALES` | язык сообщений по умолчанию (`ru`) и список локалей (`ru,en`) |

Только для [docker-compose.yml](../docker-compose.yml): `CRM_DOMAIN` — хост веб-интерфейса, `CRM_MCP_DOMAIN` — хост MCP-сервера; обе обязательны для подстановки в правила Traefik.

Секреты (`CRM_SECRET_KEY`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`, `CRM_BACKUP_ENCRYPTION_KEY`) не логируются и не возвращаются в ответах API. Не коммитьте `.env`.

## Docker и compose

Образы собираются из [Dockerfile](../Dockerfile) (multi-stage, `python:3.12-slim` и `uv`, непривилегированный пользователь `crm`, uid/gid 1000):

| Цель сборки | Что внутри | Команда |
|---|---|---|
| `backend` | ядро и `field_modules/`, `uvicorn` на `:8000`, `postgresql-client` (PostgreSQL 17.12), `EXPOSE 8000`, `HEALTHCHECK` на `/health` | `docker build --target backend -t crm-backend .` |
| `mcp` | MCP-сервер, `crm-mcp serve`, `CRM_MCP_HOST=0.0.0.0`, `EXPOSE 8765` | `docker build --target mcp -t crm-mcp .` |
| `web` | сборка фронтенда (`node:22-alpine`, `pnpm@12.25.1`) и раздача `nginx:1.27-alpine`, `/api` проксируется на `http://api:8000` | `docker build --target web -t crm-web .` |

Compose-стек ([docker-compose.yml](../docker-compose.yml)) рассчитан на Dokploy:

- внешняя сеть `dokploy-network`, ни одного `ports`; наружу открыты только `expose` и метки Traefik (`websecure`, `letsencrypt`) у `web` (`CRM_DOMAIN`, порт 80) и `mcp` (`CRM_MCP_DOMAIN`, порт 8765); `api` доступен внутри сети через nginx `web` (`/api`) и MCP;
- одноразовые сервисы: `migrate` (`alembic upgrade head`) → `bootstrap` (`crm init`), затем `api` (`depends_on` по `service_completed_successfully` от обоих), `mcp` (от `api` и завершённого `bootstrap`) и `web` (от `api`);
- обязательные переменные при разборе compose: `DATABASE_URL`, `CRM_SECRET_KEY`, `CRM_SUPERADMIN_EMAIL`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`, `CRM_DOMAIN`, `CRM_MCP_DOMAIN`; `CRM_AUTO_MODE`, `CRM_TOKEN_TTL_SECONDS`, `CRM_REFRESH_TOKEN_TTL_SECONDS`, `CRM_PASSWORD_RESET_TTL_SECONDS`, `CRM_PASSWORD_MIN_LENGTH`, `CRM_LOGIN_MAX_ATTEMPTS`, `CRM_LOGIN_LOCKOUT_SECONDS`, `CRM_FIELD_MODULES_ALLOWLIST`, `CRM_SKILL_AUTOBUILD` имеют значения по умолчанию;
- PostgreSQL в стек не входит: `DATABASE_URL` смотрит на внешний сервер;
- тома `crm_data` (`/data` в `api` и `mcp`, там же `/data/skill`), `crm_backups` (`/backups` в `api`) и `crm_attachments` (`/attachments` в `api`) переживают редеплой; сервис `api` получает `CRM_BACKUP_DIR=/backups` и `CRM_ATTACHMENTS_DIR=/attachments`, каталоги в томах принадлежат `crm` (uid 1000, Dockerfile создаёт `/attachments` и выставляет владельца). Копии и вложения пишутся только в локальные тома, внешняя выгрузка — задача оператора (rsync/s3 по тому).

Проверка конфигурации и сборки:

```bash
docker compose config --quiet
docker build --target backend -t crm-backend .
docker build --target mcp -t crm-mcp .
docker build --target web -t crm-web .
```

В CI эти же сборки и `docker compose config --quiet` выполняются джобами `docker` и `compose` (см. [ARCHITECTURE.md](../ARCHITECTURE.md#ci)).

### PostgreSQL

PostgreSQL — БД по умолчанию: `DATABASE_URL` в `Settings` равен `postgresql+psycopg://crm:crm@localhost:5432/crm`. Приложение работает через async SQLAlchemy 2.0: `AsyncEngine`/`AsyncSession` с драйвером `asyncpg` для PostgreSQL и `aiosqlite` для SQLite; `DATABASE_URL` задаётся один в синхронной форме (`postgresql+psycopg://crm:crm@localhost:5432/crm`, `postgresql://…` или `sqlite:///dev.db`) и нормализуется в async-драйвер внутри `backend/crm_core/db.py`; для Alembic и веток `pg_dump`/`pg_restore` сохраняется синхронный драйвер `psycopg`. Зависимости `asyncpg`, `aiosqlite`, `sqlalchemy[asyncio]` и dev-зависимость `pytest-asyncio` указаны в `backend/pyproject.toml` и `backend/uv.lock` (обновлён и `mcp_server/uv.lock`). Для локальной разработки и быстрых тестов используйте явный SQLite URL, например `DATABASE_URL=sqlite:///dev.db` (относительный путь — от `backend/`).

Миграция `0001_core_initial` содержит ветки для PostgreSQL (JSONB, GIN-индекс по `records.data`), `0006_background_migrations` добавляет таблицу задач фоновой миграции `migration_jobs`, а `0007_search_tsv` — диалектно-условную generated-колонку `records.search_tsv` (`tsvector` из значений `data`, конфигурация `CRM_SEARCH_CONFIG` — `russian` или `simple`) с GIN-индексом `ix_records_search_tsv`; на SQLite миграция пропускается. `0008_scoped_keys_roles_fields` добавляет `api_keys`, `roles`, `user_roles` и права на поля/строки в `collection_permissions`, `0009_module_trust` — таблицу доверенных хэшей `module_trusts` и `module_registrations.sha256`, `0010_auth_lifecycle` — `auth_sessions`, `refresh_tokens`, `password_reset_tokens` и счётчик попыток входа в `users`, `0011_tenancy` — таблицу `tenants`, колонку `tenant_id` (NOT NULL, FK, индекс) во всех доменных таблицах, тенант `default` и backfill, составные уникальные ключи, `0012_audit_triggers` — триггеры PostgreSQL против `UPDATE`/`DELETE`/`TRUNCATE` по `audit_log` (на SQLite — `BEFORE UPDATE`/`DELETE` с `RAISE(ABORT)`), `0013_idempotency` — таблицу ключей идемпотентности записей `idempotency_keys`, `0014_crm_contacts`…`0019_task_queue` — доменные таблицы CRM, `0020_crm_attachments` — вложения, `0021_crm_import_export` — задачи импорта и `external_id`, `0022_crm_dedup` — историю слияний и `merged_into_id`, `0023_crm_webhooks` — outbox/вебхуки/доставки, `0024_crm_automations` — автоматизации и запуски, `0025_user_locale` — `users.locale`, `0026_views` — таблицу `views` (представления коллекций) (head — `0026_views`). Поиск `q` на PostgreSQL использует `search_tsv @@ websearch_to_tsquery`, на SQLite — `LIKE` с экранированием.

### Мультитенантность и PostgreSQL

Тенант по умолчанию — `default` (id `1`): без заголовка `X-Tenant` поведение однодоменное. Тенанты создаются через `crm tenants create --slug <slug> --name <имя>` или `POST /api/tenants` (только платформенный суперадминистратор). Пользователи и ключи агента привязаны к своему тенанту; платформенный суперадминистратор может переключать тенант заголовком `X-Tenant`.

PostgreSQL Row-Level Security (RLS) не используется: изоляция тенантов обеспечивается на уровне приложения — обязательным `tenant_id`, составными уникальными ключами и фильтрацией ORM-запросов в `backend/crm_core/tenancy.py`. При добавлении прямых SQL-запросов в обход ORM нужно вручную ограничивать выборку по `tenant_id`.

Интеграционные тесты на реальном PostgreSQL помечены маркером `pg`: `backend/tests/test_search_pg.py`, `backend/tests/test_pg_integration.py` (миграции с нуля до head и откат на шаг, CRUD, индексы, агрегации, курсоры, мягкое удаление, связи, фоновая миграция, `search_tsv`) и `test_postgres_backup_and_verify` в `backend/tests/test_backup.py`. Фикстура `pg_url` в `backend/tests/conftest.py` создаёт отдельную базу в `CRM_TEST_DATABASE_URL` на время теста и удаляет её после; без `CRM_TEST_DATABASE_URL` PG-тесты пропускаются. Локальный запуск:

```bash
docker run --rm -d --name crm-pg -p 55432:5432 \
  -e POSTGRES_PASSWORD=crm -e POSTGRES_USER=crm -e POSTGRES_DB=crm postgres:17
cd backend
CRM_TEST_DATABASE_URL=postgresql+psycopg://crm:crm@localhost:55432/crm uv run pytest -m pg
docker rm -f crm-pg
```

Для `test_backup.py` в `PATH` нужны `pg_dump` и `pg_restore` (см. [backup.md](backup.md#ветка-postgresql)). В CI джоба `backend-pg` поднимает сервис `postgres:16-alpine`, устанавливает `postgresql-client` и запускает `uv run pytest -m pg` с `CRM_TEST_DATABASE_URL=postgresql+psycopg://crm:crm@localhost:5432/crm`; SQLite-прогон `uv run pytest` идёт параллельно в джобе `backend`.

Сгенерировать SQL миграций без подключения к серверу:

```bash
cd backend
DATABASE_URL=postgresql+psycopg://user:password@host/dbname uv run alembic upgrade head --sql
```

Перед продакшеном примените миграции на тестовом сервере (`crm init` или `alembic upgrade head`) и проверьте `/ready`.

## Порядок развёртывания

### 1. Инициализация ядра

```bash
cd backend
uv run crm init
```

`crm init` выполняет миграции (`alembic upgrade head`), загружает модули полей, создаёт суперадминистратора из `CRM_SUPERADMIN_*` (если его нет) и синхронизирует реестр модулей.

### 2. Запуск ядра

```bash
cd backend
uv run uvicorn crm_core.main:app --host 127.0.0.1 --port 8000
```

Ядро должно работать первым: MCP-сервер проверяет его при старте и в `/health`.

### 3. Запуск MCP-сервера

```bash
cd mcp_server
uv run crm-mcp serve        # по умолчанию 127.0.0.1:8765, эндпоинт /mcp
```

### 4. Сборка фронтенда

```bash
cd frontend
pnpm install
pnpm build                  # tsc --noEmit && vite build
```

Фронтенд собирается в статику (`frontend/dist/`). Для раздачи есть `frontend/nginx.conf` и цель `web` в `Dockerfile`: nginx отдаёт SPA и проксирует `/api` на `http://api:8000`; в compose сервис `web` публикуется через Traefik (`CRM_DOMAIN`). В dev-режиме `pnpm dev` запросы `/api` проксируются на `CRM_API_TARGET` (по умолчанию `http://127.0.0.1:8000`).

E2E-тесты фронтенда запускаются Playwright и сами поднимают окружение: `frontend/e2e/start-backend.sh` создаёт временную SQLite-БД, выполняет `uv run crm init` с суперадминистратором и запускает ядро, `pnpm dev` отдаёт интерфейс с проксированием `/api` на это ядро. Команды из `frontend/`:

```bash
pnpm e2e:install            # поставить chromium для Playwright
pnpm e2e                    # сценарии: вход, раздел, запись, представления, админка, тема, язык
```

В CI работает отдельная параллельная джоба `frontend-e2e` (кэш браузеров, `playwright install --with-deps chromium`, `pnpm e2e`).

### 5. Установка skill-пакета (для агента)

```bash
cd mcp_server
uv run crm-mcp skill install
```

Команда устанавливает или обновляет пакет в целевом агенте. Подробности и коды ошибок — в [skill-package.md](skill-package.md).

## Проверка

Ядро отдаёт статус без аутентификации:

```bash
curl -s http://127.0.0.1:8000/health   # 200 {"status":"ok"} — процесс жив
curl -s http://127.0.0.1:8000/ready    # 200 {"status":"ready"} или 503 not_ready
```

- `GET /health` отвечает `200 {"status": "ok"}` без обращения к БД; этот же путь использует `HEALTHCHECK` образа `backend`.
- `GET /ready` выполняет `SELECT 1` и сверяет текущую ревизию Alembic с head: при недоступной БД или неприменённых миграциях — `503` с конвертом ошибки и кодом `not_ready`.

MCP-сервер отдаёт статус на `GET /health` (открыт без ключа):

```bash
curl -s http://127.0.0.1:8765/health
```

- `200` и `"status": "ok"` — MCP-сервер работает, ядро (`GET /api/meta`) доступно и совместимо;
- `503` и `"status": "degraded"` — ядро недоступно или несовместимо; в поле `core` указаны детали.

## Приёмочная проверка

Сквозной сценарий приёмки (OpenSpec 8.1–8.9) — `scripts/e2e_acceptance.py`. Запуск из каталога `mcp_server/`:

```bash
cd mcp_server
uv run python ../scripts/e2e_acceptance.py
uv run python ../scripts/e2e_acceptance.py --scenario autoservice
```

Флаг `--scenario`: `all` (по умолчанию) — шаги 1–8 и сценарий «CRM для автосервиса» (8.5), `acceptance` — только шаги 1–8, `autoservice` — шаг 1 и сценарий автосервиса. Тот же сценарий автосервиса выполняется в pytest `mcp_server/tests/test_autoservice_scenario.py` в режимах `http` и `embedded`. Порты по умолчанию — `8011` (ядро), `8866` (MCP) и `8867` (MCP с узким ключом для проверки scopes); при занятости задаются флагами `--core-port`, `--mcp-port`, `--narrow-port`.

Что делает скрипт:

- создаёт временную рабочую копию: каталог в `tempfile` (`crm-e2e-*`), в нём SQLite-БД `core.db`, копию `field_modules/` и `home/` как `HOME`;
- запускает ядро на `127.0.0.1:8011` и MCP-сервер на `127.0.0.1:8866`; оба процесса останавливаются в `finally`;
- не трогает `backend/crm.db`, `~/.claude` и `~/.codex` (skill-пакет ставится в tmp `HOME`);
- задаёт `CRM_SKILL_DIST_DIR` во временный каталог `dist-skill` внутри рабочей копии: сборка пакета (автосборка при старте MCP на шаге 1 и `skill check` на шаге 7) пишется только туда;
- проверяет, что `<repo>/dist` не изменился: хэши артефакта снимаются до прогона и сравниваются на шаге 7 (`repo_dist_snapshot`/`changed_sources`); при расхождении шаг завершается `FAIL`;
- проверяет, что исходники репозитория не изменились во время прогона (сценарий не требует правок кода).

Шаги (соответствуют `STEPS` в скрипте):

| № | Задача OpenSpec | Что проверяется |
|---|---|---|
| 1 | 8.1 | `crm init`; вход суперадминистратора из ENV; `/api/meta` = 200; MCP без `CRM_MCP_API_KEY` не стартует; с ключом `/health` = `ok` |
| 2 | 8.6 | `/mcp` без ключа и с неверным ключом → `401 UNAUTHORIZED`, ключ не попадает в ответ |
| 3 | 8.2, 8.5 | генерация схемы через MCP → `pending`, классификация `additive`, применение, раздел в `get_navigation`, создание записи |
| 4 | 8.3 | тестовый модуль поля в tmp `field_modules`, `rescan_modules(confirm=true)` + `trust_module(confirm=true)`, `add_field`, запись с новым полем |
| 5 | 8.4 | пользователь с выданным правом видит только свой раздел; чужой → `403 FORBIDDEN` |
| 6 | 8.7 | в аудите есть `draft.apply` и `record.create` от агента |
| 7 | 8.8 | `skill install --agent claude-code` в tmp HOME, `skill check` с кодом 0, URL и ключ в манифесте, tools из манифеста есть на сервере, `check_skill_compatibility` → совместимо |
| 8 | 8.9 | пакет с `skill_version` 0.2.0 → `skill check` с кодом 3 и `SKILL_VERSION_MISMATCH` |
| 9 | 8.5 | сценарий «CRM для автосервиса» через MCP: коллекции `clients`, `cars`, `work-orders`, `parts` с `ref`/`lookup`/`unique` и черновиками `create → preview → apply`; контакты, компании, сделки, воронка «Ремонт» со стадиями и правилами переходов; задачи и напоминания; создание, правка, `soft delete`/`restore`, `on_delete restrict`, курсорная пагинация, `search_records`, bulk create; переход сделки (запрещённый → `INVALID_STAGE_TRANSITION`); отчёт по воронке с ожидаемыми числами; аудит мутаций агента; узкий ключ получает `forbidden_scope` |

Вывод — строка `PASS` или `FAIL` на каждый шаг. Код выхода: `0`, если все шаги прошли; `1` при любом сбое (тогда печатаются логи процессов). Временная директория при сбое сохраняется, путь выводится в начале прогона; при успехе удаляется автоматически (`shutil.rmtree` в `main()`).

Требования: файл `.env` с `CRM_SECRET_KEY`, `CRM_SUPERADMIN_*` и `CRM_MCP_API_KEY` не обязателен — скрипт задаёт собственные значения в окружении процессов. Порты 8011, 8866 и 8867 (в режиме со сценарием автосервиса) должны быть свободны; если заняты, задайте свободные флагами или скрипт завершится с ошибкой до запуска шагов.

Ограничение: прогон выполнен на SQLite во временной директории. PostgreSQL в приёмке не проверяется (см. раздел [PostgreSQL](#postgresql)).

## Демо-данные

Скрипт `scripts/seed_autoservice_demo.py` наполняет запущенное ядро демо-CRM автосервиса: коллекции «Клиенты», «Автомобили», «Заказ-наряды», «Услуги» и «Запчасти» с пунктами меню, связями `ref`/`lookup`/`rollup` и представлениями, воронку «Ремонт», компании, контакты, сделки, задачи с напоминаниями, комментарии и роли с демо-пользователями. Запуск из `backend/`:

```bash
uv run python ../scripts/seed_autoservice_demo.py --core-url http://127.0.0.1:8000
```

Адрес ядра по умолчанию — `CRM_CORE_URL` из `.env`, учётные данные суперадминистратора — `CRM_SUPERADMIN_EMAIL` и `CRM_SUPERADMIN_PASSWORD`; флаг `--core-url` переопределяет адрес. Повторный запуск не создаёт дублей: коллекции проверяются по slug, записи — по уникальным полям, CRM-сущности — по `external_id` и ключам идемпотентности. Пароль демо-пользователей берётся из `CRM_DEMO_PASSWORD` (им же синхронизируется у существующих пользователей) или генерируется при создании и печатается в stdout один раз; в конце скрипт выводит сводку и результаты проверок списков, kanban-доски и отчётов воронки.
