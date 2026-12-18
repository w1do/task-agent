# Архитектура

## Обзор

CRM состоит из ядра на Python (`backend/crm_core`), каталога модулей полей (`field_modules/`) и клиентских частей: MCP-сервера агента (`mcp_server/`, см. [mcp-tools.md](mcp-tools.md)) и skill-пакета, который собирается из него (см. [skill-package.md](skill-package.md)).

Гибридное хранение:
- **реляционные метаданные** — коллекции, поля, меню, версии, права, аудит (`backend/crm_core/models.py`: `collections`, `fields`, `menu_items`, `collection_versions`, `settings`, `AuditLog`, `Draft`, `ModuleRegistration`);
- **записи** — таблица `Record` с JSON-полем `data` (на PostgreSQL — JSONB через variant).

Структура:

```
frontend/          # веб-интерфейс (Vite + React + TypeScript), см. раздел «Фронтенд»
backend/crm_core/
  main.py          # create_app, lifespan, обработчики ошибок
  config.py        # Settings (pydantic-settings), CORE_VERSION, API_VERSION
  modules_registry.py  # ModuleSpec, ModuleRegistry, зависимости и топологическая проверка
  app_modules.py   # встроенные ModuleSpec: роутеры, MCP-описания, миграции, фоновые задачи
  cli.py           # команды crm init / crm catalog
  errors.py        # CrmError и коды ошибок
  db.py            # AsyncEngine/AsyncSession, нормализация URL, запрет мутаций audit_log
  context.py       # AppContext: настройки, async engine, async_sessionmaker, реестр модулей
  models.py        # SQLAlchemy-модели
  api/             # роутеры FastAPI, включаются через ModuleSpec из реестра модулей
  services/        # бизнес-логика: access, audit, auth, backup, catalog, collections,
                   # drafts, modules, navigation, records, schema_sim, schema_gen,
                   # settings, users, versions, views, board
  fields/          # манифест модуля и реестр (manifest.py, registry.py)
crm_domain/        # доменный слой поверх ядра: модули, модели, сервисы, роутеры
  contacts/        # контакты и компании
  pipelines/       # воронки, стадии и правила переходов
  deals/           # сделки и история стадий
  tasks/           # задачи и напоминания
  timeline/        # активности, комментарии, упоминания, уведомления
  task_queue/      # фоновая очередь задач
  attachments/     # вложения, хранилище, подписанные ссылки
  import_export/   # импорт/экспорт CSV/XLSX
  dedup/           # поиск и слияние дублей
  webhooks/        # outbox событий и доставка вебхуков
  automations/     # автоматизации и in-app уведомления
  reports/         # отчёты по воронке, выручке и менеджерам
  domain_modules.py  # ModuleSpec доменных модулей и обработчики очереди
backend/crm_core/i18n/  # каталоги сообщений ru.json и en.json
field_modules/     # модули полей: manifest.json + module.py
```

## Конфигурация и старт

Настройки — `backend/crm_core/config.py` (`Settings`, `get_settings()`). Читаются из переменных окружения и из файла `.env` в корне репозитория. Секреты обёрнуты в `SecretStr`.

| Переменная | Обязательна | По умолчанию | Назначение |
|---|---|---|---|
| `CRM_SECRET_KEY` | да | — | ключ подписи JWT |
| `CRM_SUPERADMIN_EMAIL` | да | — | email суперадминистратора, создаётся при старте |
| `CRM_SUPERADMIN_PASSWORD` | да | — | пароль суперадминистратора |
| `CRM_MCP_API_KEY` | да | — | ключ агента для заголовка `X-CRM-Agent-Key`; при `crm init`/старте превращается в legacy-запись `ApiKey` с явными scopes (не суперадминистратор) |
| `DATABASE_URL` | нет | `postgresql+psycopg://crm:crm@localhost:5432/crm` | строка подключения SQLAlchemy; SQLite — только явным URL для dev/тестов |
| `CRM_AUTO_MODE` | нет | `false` | автоприменение безопасных черновиков |
| `CRM_MIGRATION_INLINE_LIMIT` | нет | `1000` | порог записей для синхронной миграции при применении черновика |
| `CRM_MIGRATION_BATCH_SIZE` | нет | `200` | размер пакета фоновой миграции записей |
| `CRM_MIGRATION_WORKER_ENABLED` | нет | `true` | обработчик фоновых миграций в `lifespan` ядра |
| `CRM_SEARCH_CONFIG` | нет | `russian` | конфигурация полнотекстового поиска PostgreSQL (`russian`/`simple`) для `search_tsv` и `websearch_to_tsquery` |
| `CRM_FIELD_MODULES_DIR` | нет | `../field_modules` | каталог модулей полей (относительный путь — от `backend/`) |
| `CRM_FIELD_MODULES_ALLOWLIST` | нет | пусто | разрешённые корневые каталоги модулей полей через запятую; пусто — только `CRM_FIELD_MODULES_DIR` |
| `CRM_BULK_MAX_RECORDS` | нет | `100` | лимит записей в одной bulk-операции; прежнее имя `CRM_MCP_BULK_LIMIT` принимается как алиас |
| `CRM_ENABLED_MODULES` | нет | все встроенные модули | включённые модули приложения через запятую: `core`, `auth`, `keys`, `tenants`, `schema`, `records`, `modules`, `audit`, `backups`, `migrations`, `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, `crm_attachments`, `crm_import_export`, `crm_dedup`, `crm_webhooks`, `crm_automations`, `crm_reports`; зависимости подключаются автоматически |
| `CRM_ATTACHMENTS_DIR` | нет | `../attachments` | каталог локального хранилища вложений (относительный путь — от `backend/`) |
| `CRM_ATTACHMENT_MAX_BYTES` | нет | `10485760` | максимальный размер вложения, байт |
| `CRM_ATTACHMENT_LINK_TTL_SECONDS` | нет | `300` | срок жизни подписанной ссылки на скачивание |
| `CRM_IMPORT_MAX_BYTES` | нет | `2000000` | максимальный размер файла импорта, байт |
| `CRM_IMPORT_MAX_ROWS` | нет | `5000` | максимальное число строк импорта |
| `CRM_IMPORT_INLINE_LIMIT` | нет | `200` | строк импорта, обрабатываемых синхронно; больше — через очередь |
| `CRM_EXPORT_MAX_ROWS` | нет | `10000` | максимальное число строк экспорта |
| `CRM_WEBHOOK_ALLOW_PRIVATE` | нет | `false` | разрешить вебхуки на приватные/loopback адреса (dev/тесты) |
| `CRM_WEBHOOK_TIMEOUT_SECONDS` | нет | `5.0` | таймаут доставки вебхука |
| `CRM_WEBHOOK_MAX_RESPONSE_BYTES` | нет | `65536` | лимит читаемого ответа вебхука |
| `CRM_AUTOMATION_MAX_DEPTH` | нет | `3` | максимальная глубина цепочки автоматизаций |
| `CRM_DEFAULT_LOCALE` | нет | `ru` | язык сообщений по умолчанию |
| `CRM_LOCALES` | нет | `ru,en` | поддерживаемые локали через запятую |
| `CRM_TASK_QUEUE_WORKER_ENABLED` | нет | `true` | запускать обработчик фоновой очереди задач в `lifespan` ядра |
| `CRM_TASK_QUEUE_POLL_SECONDS` | нет | `1.0` | пауза между опросами очереди |
| `CRM_TASK_QUEUE_LOCK_SECONDS` | нет | `300` | срок блокировки задачи воркером |
| `CRM_TASK_QUEUE_RETRY_BASE_SECONDS` | нет | `5` | базовая задержка экспоненциального ретрая |
| `CRM_TASK_QUEUE_MAX_ATTEMPTS` | нет | `3` | число попыток задачи по умолчанию |
| `CRM_TOKEN_TTL_SECONDS` | нет | `900` (15 мин) | срок жизни access JWT |
| `CRM_REFRESH_TOKEN_TTL_SECONDS` | нет | `2592000` (30 дней) | срок жизни refresh-токена |
| `CRM_PASSWORD_RESET_TTL_SECONDS` | нет | `3600` | срок жизни одноразового токена сброса пароля |
| `CRM_PASSWORD_MIN_LENGTH` | нет | `8` | минимальная длина пароля |
| `CRM_LOGIN_MAX_ATTEMPTS` | нет | `5` | число неудачных попыток входа до блокировки |
| `CRM_LOGIN_LOCKOUT_SECONDS` | нет | `900` | длительность блокировки входа |
| `CRM_CORS_ORIGINS` | нет | пусто | разрешённые источники CORS через запятую; `*` не действует при credentials |
| `CRM_TRUSTED_PROXIES` | нет | пусто | доверенные IP/сети/имена прокси через запятую для `X-Forwarded-For` |
| `CRM_HSTS_ENABLED` | нет | `false` | отдавать `Strict-Transport-Security` |
| `CRM_MAX_BODY_BYTES` | нет | `1048576` | максимальный размер тела запроса, байт (минимум 1024) |
| `CRM_RATE_LIMIT_ENABLED` | нет | `true` | применять rate limit |
| `CRM_RATE_LIMIT_WINDOW_SECONDS` | нет | `60` | окно rate limit, секунды |
| `CRM_RATE_LIMIT_IP_REQUESTS` | нет | `600` | запросов с одного IP за окно |
| `CRM_RATE_LIMIT_SUBJECT_REQUESTS` | нет | `600` | запросов по ключу/пользователю за окно |
| `CRM_RATE_LIMIT_LOGIN_REQUESTS` | нет | `30` | запросов входа/refresh с одного IP за окно |
| `CRM_RATE_LIMIT_RESET_REQUESTS` | нет | `20` | запросов сброса пароля с одного IP за окно |
| `CRM_LOG_LEVEL` | нет | `INFO` | уровень логирования |
| `CRM_LOG_JSON` | нет | `true` | JSON-логи; `false` — консольный рендер |
| `CRM_LOG_STREAM` | нет | `stdout` | поток логов: `stdout` или `stderr` |
| `CRM_BACKUP_DIR` | нет | `../backups` | каталог резервных копий (относительный путь — от `backend/`) |
| `CRM_BACKUP_KEEP` | нет | `7` | сколько последних копий хранить (≥ 1) |
| `CRM_BACKUP_ENCRYPTION_KEY` | нет | не задана | ключ Fernet для шифрования копий; пусто — без шифрования |
| `CRM_BACKUP_SCHEDULE_CRON` | нет | `0 3 * * *` | расписание копий, 5 полей cron, UTC |
| `CRM_BACKUP_SCHEDULER_ENABLED` | нет | `false` | фоновый планировщик копий в `lifespan` |

Относительный путь SQLite разрешается относительно `backend/` (`normalize_database_url`). Слой хранения — SQLAlchemy 2.0 `AsyncEngine`/`AsyncSession`: `DATABASE_URL` задаётся один в синхронной форме (`postgresql+psycopg://…`, `postgresql://…` или `sqlite:///…`), а `backend/crm_core/db.py` переводит его в async-драйвер (`postgresql+asyncpg` или `sqlite+aiosqlite`) для приложения и в синхронный (`psycopg` или SQLite) для Alembic и веток `pg_dump`/`pg_restore`. На PostgreSQL поиск `q` идёт по generated-колонке `search_tsv` (`tsvector`, GIN-индекс, миграция `0007_search_tsv`) через `websearch_to_tsquery` с конфигурацией `CRM_SEARCH_CONFIG`; на SQLite остаётся `LIKE` без учёта регистра с экранированием. Мультитенантность: таблица `tenants` и колонка `tenant_id` во всех доменных таблицах (миграция `0011_tenancy`), тенант по умолчанию `default`, составные уникальные ключи с `tenant_id`, фильтрация запросов через `backend/crm_core/tenancy.py`; PostgreSQL RLS не используется, изоляция — на уровне приложения. Аудит защищён от `UPDATE`/`DELETE`/`TRUNCATE` триггерами БД (миграция `0012_audit_triggers`; на SQLite — `BEFORE UPDATE`/`DELETE` с `RAISE(ABORT)`). HTTP-безопасность (rate limit, CORS, security-заголовки, лимит тела, доверенные прокси) — `backend/crm_core/http_security.py`. Переменные MCP-сервера (`CRM_CORE_URL`, `CRM_MCP_MODE`, `CRM_MCP_DISABLED_MODULES`, `CRM_MCP_HOST`, `CRM_MCP_PORT`, `CRM_TENANT`, `CRM_SKILL_DIST_DIR`, `CRM_SKILL_AUTOBUILD`) описаны в [mcp-tools.md](mcp-tools.md#переменные-окружения) и [skill-package.md](skill-package.md). Фоновые миграции записей при смене схемы выполняет in-process обработчик в `lifespan` (`services/migrations.py`, очередь `AppContext.migration_queue`); задачи пишутся в `migration_jobs` (Alembic `0006_background_migrations`), статус и прогресс — `GET /api/migrations`, `crm migrations list|run` и MCP `list_migrations`.

При запуске (`main.py`, lifespan):

1. `auth_service.ensure_superadmin(...)` — создание суперадминистратора из ENV, если его нет (повторный запуск не дублирует пользователя);
2. `api_keys_service.ensure_legacy_key(...)` — legacy-ключ `ApiKey` из `CRM_MCP_API_KEY` с явными scopes и пометкой `legacy` (в аудите `details.key_id`/`details.legacy`, actor `agent`);
3. `modules_service.load_registry(...)` — загрузка модулей полей из allowlist с проверкой доверенных хэшей `ModuleTrust`;
4. `modules_service.sync_registrations(...)` — синхронизация реестра модулей с БД;
5. для каждого включённого `ModuleSpec` выполняются `startup_tasks` (создание воронки по умолчанию модулем `crm_pipelines`);
6. для каждого включённого `ModuleSpec` из реестра приложения создаются фоновые задачи из поля `background_tasks`, если настройка модуля их разрешает (планировщик бэкапов `backup_service.run_backup_scheduler` при `CRM_BACKUP_SCHEDULER_ENABLED=true`, обработчик миграций `migrations_service.run_worker` при `CRM_MIGRATION_WORKER_ENABLED=true`, воркер очереди `task_queue/service.py::run_worker` при `CRM_TASK_QUEUE_WORKER_ENABLED=true`); при остановке задачи отменяются.

### Реестр модулей приложения

`backend/crm_core/modules_registry.py` описывает `ModuleSpec` (имя, название, версия, зависимости, роутеры FastAPI, `mcp_tool_specs` с `name`/`scope`/`description`, миграции с путём и ревизиями, фабрики фоновых корутин, `startup_tasks`, `job_handlers`, права, scopes, локали) и `ModuleRegistry` с регистрацией, проверкой зависимостей и топологической сортировкой. Встроенные модули и их `ModuleSpec` собраны в `backend/crm_core/app_modules.py`: `core` (`meta`, `health`, `settings`, `catalog`, `navigation`), `auth` (`auth`, `users`, `roles`), `keys`, `tenants`, `schema` (`collections`, `drafts`, `schema`), `records`, `modules` (модули полей), `audit`, `backups`, `migrations`. Доменные модули собраны в `backend/crm_domain/domain_modules.py` и описаны в [crm-domain.md](crm-domain.md): `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, `crm_attachments`, `crm_import_export`, `crm_dedup`, `crm_webhooks`, `crm_automations`, `crm_reports`.

Роутеры приложения собираются в `create_app` (`backend/crm_core/main.py`) только из `ModuleSpec` модулей, выбранных `Settings.enabled_modules` (`CRM_ENABLED_MODULES`); жёсткого списка роутеров в `backend/crm_core/api/__init__.py` нет. Выключенный модуль не подключает свои роутеры, его эндпоинты отвечают `404`, а фоновые задачи не запускаются. Зависимости включаются транзитивно, порядок подключения — топологический; циклы, неизвестные зависимости, дубли и неизвестные имена в `enabled_modules` отклоняются `ModuleRegistryError`.

Новый модуль подключается без правки ядра: его `ModuleSpec` регистрируют в `ModuleRegistry` программно (например, передав реестр в `create_app(settings, module_registry=...)`) и добавляют имя в `enabled_modules`. `GET /api/meta` возвращает `enabled_modules` и `modules` с возможностями включённых модулей (MCP-описания, scopes, права, локали, миграции, фоновые задачи, маршруты); CLI `crm modules-app list` выводит тот же перечень в JSON. Проверка — `backend/tests/test_module_registry.py`.

Если схема БД не создана, приложение завершится с сообщением о необходимости миграций.

Логи пишутся structlog в `stdout`/`stderr` (JSON по умолчанию), секреты маскируются; middleware задаёт `X-Request-ID`/`X-Trace-ID`, значения попадают в логи и `error.trace_id`. Каталоги сообщений i18n — `backend/crm_core/i18n/ru.json`/`en.json`; язык ответа определяется `Accept-Language`, `User.locale` и настройкой проекта `locale` с fallback на `CRM_DEFAULT_LOCALE`. Проверка состояния — `GET /health` и `GET /ready`, полное описание потоков и деплоя — в [ARCHITECTURE.md](../ARCHITECTURE.md), резервного копирования — в [backup.md](backup.md).

### Инициализация: `crm init`

Команда `crm` определена в `backend/pyproject.toml` (`[project.scripts]`, `crm = "crm_core.cli:main"`). Подкоманда `init` (`cli.py::cmd_init`):

1. выполняет `alembic upgrade head`;
2. создаёт legacy-ключ агента из `CRM_MCP_API_KEY`;
3. доверяет встроенным модулям полей по текущим хэшам (`bootstrap_module_trust`), загружает их из allowlist;
4. вызывает `ensure_superadmin`;
5. вызывает `modules_service.sync_registrations`;
6. печатает путь к БД, данные суперадминистратора и список модулей.

Дополнительно доступна команда `crm keys create --name <имя> --scopes <scopes> [--expires-days N]`,
`crm keys list` и `crm keys revoke <id>` — выпуск, список и отзыв scoped-ключей агента.
Тенанты создаются и перечисляются командами `crm tenants create --slug <slug> --name <имя>` и `crm tenants list` (REST — `/api/tenants`, только платформенный суперадминистратор).

```bash
cd backend
crm init
```

### Каталог: `crm catalog`

`cli.py::cmd_catalog` строит каталог через `catalog_service.build_catalog` и выводит его.

```bash
crm catalog                          # JSON в stdout
crm catalog --format md              # Markdown в stdout
crm catalog --out catalog.json       # JSON в файл
crm catalog --out catalog.md         # Markdown: формат выбирается по расширению .md
```

Правила выбора формата: если `--out` оканчивается на `.md`, выводится Markdown; иначе — JSON. Без `--out` вывод идёт в stdout.

### Локальный запуск

```bash
# .env в корне репозитория
CRM_SECRET_KEY=change-me
CRM_SUPERADMIN_EMAIL=admin@example.com
CRM_SUPERADMIN_PASSWORD=change-me-too
CRM_MCP_API_KEY=change-me-agent-key

cd backend
alembic upgrade head        # или: crm init
uvicorn crm_core.main:app --reload
```

## Фронтенд (`frontend/`)

Стек: Vite 8, React 19, TypeScript 6, TanStack Router / Query / Table, Tailwind CSS 4 (`@tailwindcss/vite`), shadcn-подобные компоненты (`class-variance-authority`, `clsx`, `tailwind-merge`). Конфигурация — `frontend/vite.config.ts`, алиас `@` → `frontend/src`.

Команды (запускать из `frontend/`, `package.json`):

```bash
pnpm install        # зависимости
pnpm dev            # dev-сервер на http://localhost:5173
pnpm typecheck      # tsc --noEmit
pnpm lint           # eslint .
pnpm test --run     # vitest, однократный прогон
pnpm vitest --run   # то же явной командой
pnpm e2e:install    # установить chromium для Playwright
pnpm e2e            # Playwright e2e: ядро на временной SQLite + Vite dev
pnpm build          # tsc --noEmit && vite build
```

Прокси: запросы `/api` перенаправляются на `CRM_API_TARGET` (по умолчанию `http://127.0.0.1:8000`). Нужный бэкенд должен быть запущен отдельно (`uv run uvicorn crm_core.main:app --reload`).

Маршруты (`frontend/src/router.tsx`):

| Путь | Страница |
|---|---|
| `/login` | вход |
| `/` | главная |
| `/c/$slug` | раздел коллекции |
| `/admin/collections`, `/admin/collections/$slug` | администрирование коллекций и конструктор |
| `/admin/drafts`, `/admin/drafts/$draftId` | черновики |
| `/admin/users` | пользователи |
| `/admin/modules` | модули полей |
| `/admin/audit` | аудит |
| `/admin/settings` | настройки |

Маршруты `/admin/*` защищены компонентом `AdminGuard` (`frontend/src/components/AdminGuard.tsx`). Путь `/admin` без сегмента показывает ту же страницу, что и `/admin/collections`.

Тема — тёмная по умолчанию: токены в `frontend/src/theme/tokens.ts` (фон `#0B0C0A`, лаймовый акцент `#B6F23A`, радиус окна 22px, карточек 12px, зазор 8px, рейл 56px, текст 14px), CSS-переменные и базовые стили в `frontend/src/index.css`, цвета Tailwind — в `frontend/tailwind.config.js`. В `frontend/src/index.css` заданы видимый `:focus-visible` и отключение анимаций при `prefers-reduced-motion: reduce`.

Интерфейс локализован (`ru`/`en`): словари `frontend/src/i18n/ru.ts` и `frontend/src/i18n/en.ts` со строгой типизацией ключей (`UiStrings`), провайдер и хуки `useI18n`/`useT`/`useLocale` в `frontend/src/i18n/index.tsx`, хранение выбранного языка в `localStorage` (`crm.locale`, `frontend/src/i18n/locale.ts`), переключатель в рейле `frontend/src/components/SidebarNav.tsx` и на странице настроек, `document.documentElement.lang`. Форматирование дат, чисел и денег по локали — `frontend/src/i18n/format.ts` (Intl). Клиент `frontend/src/api/client.ts` отправляет `Accept-Language`; для суперадминистратора смена языка сохраняется в профиле через `PUT /api/users/{id}/locale` (`usersApi.setLocale` в `frontend/src/api/index.ts`). Ошибки API переводятся по коду с fallback на сообщение сервера (`frontend/src/lib/errors.ts`).

Поля и ячейки таблицы рендерятся по `ui_schema`: `frontend/src/fields/registry.ts` выбирает виджет по `ui_schema.widget` из динамического реестра (`registerWidget`, 18 встроенных виджетов: `text`, `textarea`, `number`, `money`, `date`, `datetime`, `select`, `multiselect`, `checkbox`, `phone`, `email`, `url`, `status`, `ref`, `ref_many`, `readonly`, `color`, `json`). Компоненты лежат в `frontend/src/fields/components/`; `ref`/`ref_many` ищут записи целевой коллекции через `recordsApi.list`, `money` переводит минорные единицы (`frontend/src/fields/money.ts`), статусы окрашиваются через `frontend/src/fields/status.ts`. Для полей без `ui_schema` работает fallback по `input_component`, имени модуля и типу; неизвестный виджет даёт `TextField`, `known: false` и предупреждение в `FieldInput`. Ячейки таблицы отображает `frontend/src/components/records/FieldValue.tsx` по `ui_schema.list_cell`. Форма записи (`frontend/src/components/records/RecordForm.tsx`, `recordPayload.ts`) отправляет partial-PATCH только изменённых полей, не шлёт пустые строки и read-only/вычисляемые поля.

Представления коллекции: `frontend/src/views/` — переключатель `ViewSwitcher.tsx` (`table`, `kanban`, `calendar`, `cards`), состояние и параметры URL (`view`, `kind`, `filter`, `sort`, `columns`, `group_by`, `date_field`, `card_fields`, `q`, `mode`) в `viewConfig.ts` и `useSectionView.ts`; панель сохранённых представлений `ViewsPanel.tsx`, `ViewRow.tsx`, редактор `ViewEditorDialog.tsx` с `FilterBuilder.tsx` (поля с `ui_schema.filter` и операторы по типу фильтра) и `ColumnPicker.tsx`, переименование `RenameViewDialog.tsx`; данные и мутации — `data.ts`, `hooks.ts` (`viewsApi`/`recordsApi`, `/views` и `/board`). Kanban (`KanbanView.tsx`, `KanbanColumn.tsx`, `KanbanCard.tsx`) группирует записи по `group_by`, догружает колонки по `next_cursor` и переносит карточки drag&drop или стрелками клавиатуры через partial-PATCH поля группировки. Календарь (`CalendarView.tsx`, `calendarDates.ts`) показывает месяц или неделю по `date_field`, листает периоды и открывает запись в редакторе. Карточки — `CardsView.tsx` и `RecordCard.tsx` по `card_fields`. Применение представления записывает его конфигурацию в search params; «сохранить текущие фильтры как вид» создаёт новое представление.

Виртуализация: `frontend/src/components/VirtualList.tsx` на `@tanstack/react-virtual` используется в колонках kanban и списке ref-combobox (`frontend/src/fields/components/RefInput.tsx`). Таблица `frontend/src/pages/section/RecordsTable.tsx` виртуализирует строки, закрепляет заголовок и догружает записи курсором при прокрутке через `useInfiniteRecords` (`frontend/src/api/hooks.ts`, `useInfiniteQuery`) вместо страничной навигации; состояние запроса раздела (`useSectionRecords.ts`) хранится в URL.

Доступность: skip-link и ориентиры (`header`, `nav`, `main`) в `frontend/src/components/layout/AppShell.tsx`, заголовки уровней (`PageHeader` — `h1`, `CardTitle` — `h2`), подписи полей и кнопок, `role="alert"`/`aria-live` у ошибок и уведомлений, focus trap с возвратом фокуса в `frontend/src/components/ui/dialog.tsx`, клавиатурная навигация по таблице, kanban и календарю, контраст токенов не ниже WCAG AA, тесты `frontend/src/__tests__/a11y.test.tsx` (контраст, axe, фокус диалогов).

Страница раздела разбита на `frontend/src/pages/section/`: хук `useSectionRecords.ts` (URL-состояние, поиск, фильтры, сортировка, бесконечная подгрузка), `useSectionMutations.ts`, `SectionHeader.tsx`, `RecordsToolbar.tsx`, `ActiveFilters.tsx`, `RecordsTable.tsx`, `RecordsPagination.tsx`, `RecordEditorDialog.tsx`, `DeleteRecordDialog.tsx`. Клиент и типы API — `frontend/src/api/types.ts`, `frontend/src/api/index.ts` (включая `ui_schema`, представления `/views` и `/board`).

Тесты фронтенда: `pnpm vitest --run` — `frontend/src/views/__tests__/views.test.tsx`, `frontend/src/views/__tests__/view-editor.test.tsx`, `frontend/src/components/records/__tests__/virtual-table.test.tsx`, `frontend/src/i18n/__tests__/i18n.test.ts` (паритет ключей и отсутствие кириллицы вне i18n), `frontend/src/__tests__/a11y.test.tsx`. Playwright e2e — `frontend/playwright.config.ts` и `frontend/e2e/*.spec.ts`: `pnpm e2e:install` ставит chromium, `pnpm e2e` поднимает ядро через `frontend/e2e/start-backend.sh` (временная SQLite-БД, `crm init`, суперадмин), Vite dev и проходит сценарии входа, раздела, создания и partial-PATCH правки записи, представлений и kanban-переноса, сохранённого вида, админки, тёмной темы и смены языка. В CI это джоба `frontend-e2e` (`frontend` и `frontend-e2e` идут параллельно).

## Связанные документы

- [api.md](api.md) — HTTP API;
- [collections.md](collections.md) — коллекции, черновики, версии, ошибки;
- [field-modules.md](field-modules.md) — модули полей;
- [mcp-tools.md](mcp-tools.md) — MCP-инструменты агента;
- [backup.md](backup.md) — резервное копирование;
- [deployment.md](deployment.md) — деплой и Docker/compose.
