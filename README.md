# task-agent

CRM на метаданных: коллекции, поля и меню хранятся в реляционной БД, записи — в таблице с JSON-полем `data`.
Изменения структуры проходят через черновик: `create → preview → apply | reject`; деструктивные операции требуют подтверждения.
Ядро — Python/FastAPI (`backend/`, пакет `crm-core`), модули полей — `field_modules/` (`manifest.json` + `module.py`).
MCP-сервер агента — `mcp_server/` (пакет `crm-mcp`): работает по HTTP поверх ядра, эндпоинт `/mcp`, доступ по ключу `CRM_MCP_API_KEY`.
Веб-интерфейс — `frontend/`: Vite + React + TypeScript.
Запуск: `uv run crm init` и `uvicorn crm_core.main:app` в `backend/`, `uv run crm-mcp serve` в `mcp_server/`, `pnpm dev` в `frontend/`.

Правила работы агентов — [AGENTS.md](AGENTS.md); документация — [docs/README.md](docs/README.md); деплой — [docs/deployment.md](docs/deployment.md).
