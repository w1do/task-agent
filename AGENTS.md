# AGENTS.md

Правила для агентов, работающих с репозиторием CRM.

## Назначение

CRM на метаданных: коллекции, поля и меню хранятся в БД и меняются через черновики. Записи — JSON. Поля — модули из `field_modules/`.

## Карта репозитория

| Путь | Что там |
|---|---|
| `backend/crm_core/` | ядро: API, сервисы, модели, CLI (`cli.py`) |
| `backend/pyproject.toml` | зависимости и команда `crm` |
| `field_modules/` | модули полей (`manifest.json` + `module.py`) |
| `openspec/` | спецификации и изменения (OpenSpec) |
| `docs/` | документация проекта, см. [docs/README.md](docs/README.md) |
| `mcp_server/` | MCP-сервер агента (пакет `crm-mcp`, `crm_mcp/`) |
| skill-пакет агента | исходники `mcp_server/crm_mcp/skill/`; артефакт сборки `dist/skill/crm-agent/` (в `.gitignore`); команды `crm-mcp skill build | install | check`; см. [docs/skill-package.md](docs/skill-package.md) |

## Запуск

```bash
# .env в корне репозитория (ENV_FILE = REPO_ROOT/.env):
# CRM_SECRET_KEY, CRM_SUPERADMIN_EMAIL, CRM_SUPERADMIN_PASSWORD, CRM_MCP_API_KEY
cd backend
uv run crm init                                   # миграции + суперадмин + модули
uv run uvicorn crm_core.main:app --reload         # API на http://127.0.0.1:8000

# MCP-сервер агента (после запуска ядра); CRM_MCP_API_KEY обязателен
cd ../mcp_server
uv run crm-mcp serve                              # HTTP, эндпоинт /mcp, по умолчанию 127.0.0.1:8765
uv run pytest                                     # тесты MCP-сервера
```

Каталог: `uv run crm catalog --out catalog.md`. Тесты и линтер: `uv run pytest`, `uv run ruff check .`. Подробнее — [docs/architecture.md](docs/architecture.md).

## Фронтенд

Веб-интерфейс — `frontend/` (Vite + React + TypeScript, TanStack Router/Query/Table, Tailwind, shadcn-подобные компоненты). Из каталога `frontend/`:

```bash
pnpm install
pnpm dev              # http://localhost:5173, /api проксируется на CRM_API_TARGET (по умолчанию http://127.0.0.1:8000)
pnpm typecheck
pnpm lint
pnpm test --run
pnpm build
```

Маршруты: `/login`, `/`, `/c/$slug`, `/admin/collections[/$slug]`, `/admin/drafts[/$draftId]`, `/admin/users`, `/admin/modules`, `/admin/audit`, `/admin/settings`. Подробнее — [docs/architecture.md](docs/architecture.md#фронтенд-frontend).

## Конвенции

- Код, тесты и конфигурация — только по задаче; документация — в `docs/` и `openspec/`.
- Каждое утверждение в документации подтверждается кодом. Не документировать догадки.
- Изменения структуры — только через черновик (`create → preview → apply`), не прямой правкой БД.
- Аудит (`AuditLog`) дописываемый; его нельзя править или удалять.

## Безопасные изменения

- Деструктивные виды (`field.remove`, `field.type_change`, `collection.delete`) требуют подтверждения при `apply`.
- Автоматический режим (`CRM_AUTO_MODE`) применяет только аддитивные черновики без ошибок.
- Откат (`POST /api/collections/{slug}/rollback`) создаёт черновик; применяет его отдельный `apply`.
- Не коммитить `.env` и ключи.

## Как добавить модуль поля

1. Создать `field_modules/<name>/manifest.json` (см. [docs/field-modules.md](docs/field-modules.md)).
2. Создать `field_modules/<name>/module.py`.
3. `POST /api/modules/rescan` или `crm init`; проверить `GET /api/modules`.

## Документация

- [docs/README.md](docs/README.md) — оглавление;
- [docs/api.md](docs/api.md) — HTTP API;
- [docs/collections.md](docs/collections.md) — черновики и ошибки;
- [docs/field-modules.md](docs/field-modules.md) — модули полей;
- [docs/mcp-tools.md](docs/mcp-tools.md) — MCP-инструменты;
- [docs/skill-package.md](docs/skill-package.md) — skill-пакет агента;
- [docs/deployment.md](docs/deployment.md) — деплой на чистый сервер и [приёмочная проверка](docs/deployment.md#приёмочная-проверка) (`scripts/e2e_acceptance.py`).
