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
  cli.py           # команды crm init / crm catalog
  errors.py        # CrmError и коды ошибок
  models.py        # SQLAlchemy-модели
  api/             # роутеры FastAPI
  services/        # бизнес-логика: records, collections, drafts, schema_sim,
                   # schema_gen, modules, users, navigation, versions, audit, settings, auth
  fields/          # манифест модуля и реестр (manifest.py, registry.py)
field_modules/     # модули полей: manifest.json + module.py
```

## Конфигурация и старт

Настройки — `backend/crm_core/config.py` (`Settings`, `get_settings()`). Читаются из переменных окружения и из файла `.env` в корне репозитория. Секреты обёрнуты в `SecretStr`.

| Переменная | Обязательна | По умолчанию | Назначение |
|---|---|---|---|
| `CRM_SECRET_KEY` | да | — | ключ подписи JWT |
| `CRM_SUPERADMIN_EMAIL` | да | — | email суперадминистратора, создаётся при старте |
| `CRM_SUPERADMIN_PASSWORD` | да | — | пароль суперадминистратора |
| `CRM_MCP_API_KEY` | да | — | ключ агента для заголовка `X-CRM-Agent-Key` |
| `DATABASE_URL` | нет | `sqlite:///backend/crm.db` | строка подключения SQLAlchemy |
| `CRM_AUTO_MODE` | нет | `false` | автоприменение безопасных черновиков |
| `CRM_FIELD_MODULES_DIR` | нет | `../field_modules` | каталог модулей полей (относительный путь — от `backend/`) |
| `CRM_TOKEN_TTL_SECONDS` | нет | `43200` (12 ч) | срок жизни JWT |

Относительный путь SQLite разрешается относительно `backend/` (`normalize_database_url`).

При запуске (`main.py`, lifespan):

1. `ctx.registry.load(...)` — загрузка модулей полей;
2. `auth_service.ensure_superadmin(...)` — создание суперадминистратора из ENV, если его нет (повторный запуск не дублирует пользователя);
3. `modules_service.sync_registrations(...)` — синхронизация реестра модулей с БД.

Если схема БД не создана, приложение завершится с сообщением о необходимости миграций.

### Инициализация: `crm init`

Команда `crm` определена в `backend/pyproject.toml` (`[project.scripts]`, `crm = "crm_core.cli:main"`). Подкоманда `init` (`cli.py::cmd_init`):

1. выполняет `alembic upgrade head`;
2. загружает модули полей;
3. вызывает `ensure_superadmin`;
4. вызывает `modules_service.sync_registrations`;
5. печатает путь к БД, данные суперадминистратора и список модулей.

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

Стек: Vite, React 18, TypeScript, TanStack Router / Query / Table, Tailwind CSS, shadcn-подобные компоненты (`class-variance-authority`, `clsx`, `tailwind-merge`). Конфигурация — `frontend/vite.config.ts`, алиас `@` → `frontend/src`.

Команды (запускать из `frontend/`, `package.json`):

```bash
pnpm install        # зависимости
pnpm dev            # dev-сервер на http://localhost:5173
pnpm typecheck      # tsc --noEmit
pnpm lint           # eslint .
pnpm test --run     # vitest, однократный прогон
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

Компоненты ввода полей — реестр `frontend/src/fields/registry.ts` (`fieldRegistry`). Ключ — значение `input_component` из манифеста модуля; дополнительно зарегистрированы имена модулей (`text`, `number`, `status`, `phone`, `first_name`, `last_name`, `requisites`). Если компонент не найден, `resolveFieldComponent` использует `TextField` и возвращает `known: false`; `FieldInput` показывает под полем строку «Неизвестный компонент ввода «…» — используется текстовое поле». Подключение собственного компонента описано в [field-modules.md](field-modules.md#подключение-компонента-ввода-на-фронтенде).

## Связанные документы

- [api.md](api.md) — HTTP API;
- [collections.md](collections.md) — коллекции, черновики, версии, ошибки;
- [field-modules.md](field-modules.md) — модули полей;
- [mcp-tools.md](mcp-tools.md) — MCP-инструменты агента.
