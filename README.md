# crm-agent

CRM на метаданных: коллекции, поля и меню хранятся в БД, записи — в таблице с JSON-полем `data`. Схема меняется черновиком: `create → preview → apply | reject`, деструктивные операции требуют подтверждения. Ядро — FastAPI (`backend/`, пакет `crm-core`), MCP-сервер агента — `mcp_server/` (`crm-mcp`), веб-интерфейс — `frontend/` (Vite + React + TypeScript), модули полей — `field_modules/`.

## Быстрый старт

Скопируйте `.env.example` в `.env` в корне репозитория и заполните обязательные переменные (`CRM_SECRET_KEY`, `CRM_SUPERADMIN_EMAIL`, `CRM_SUPERADMIN_PASSWORD`, `CRM_MCP_API_KEY`).

```bash
cd backend
uv run crm init
uv run uvicorn crm_core.main:app --reload
```

```bash
cd mcp_server
uv run crm-mcp serve
```

```bash
cd frontend
pnpm install
pnpm dev
```

## Команды

| Часть | Команды |
|---|---|
| Backend (`backend/`) | `uv run crm init`, `uv run uvicorn crm_core.main:app --reload`, `uv run crm keys create --name agent --scopes records:read:*`, `uv run crm keys list`, `uv run crm keys revoke <id>`, `uv run crm catalog --out catalog.md`, `uv run crm backup list`, `uv run pytest`, `uv run ruff check .` |
| MCP (`mcp_server/`) | `uv run crm-mcp serve`, `uv run crm-mcp list-tools --json`, `uv run crm-mcp skill build`, `uv run pytest` |
| Frontend (`frontend/`) | `pnpm install`, `pnpm dev`, `pnpm typecheck`, `pnpm lint`, `pnpm test --run`, `pnpm vitest --run`, `pnpm build`, `pnpm e2e:install`, `pnpm e2e` |
| Docker | `docker build --target backend -t crm-backend .`, `docker build --target mcp -t crm-mcp .`, `docker build --target web -t crm-web .`, `docker compose config --quiet` |

## Документация

- [ARCHITECTURE.md](ARCHITECTURE.md) — сервисы, потоки данных, БД, переменные окружения, логи, бэкапы, деплой и CI.
- [STRUCTURE.md](STRUCTURE.md) — дерево каталогов и назначение частей.
- [MAP.md](MAP.md) — фича → модуль → файлы → точки входа → REST/MCP-инструменты.
- [docs/README.md](docs/README.md) — оглавление документации; отдельно [docs/backup.md](docs/backup.md) о резервном копировании.
- [AGENTS.md](AGENTS.md) — правила работы агентов с репозиторием.
