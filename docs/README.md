# Документация CRM

| Документ | Содержание |
|---|---|
| [architecture.md](architecture.md) | структура репозитория, гибридное хранение, конфигурация, реестр модулей приложения, запуск, `crm init`, `crm catalog`, `crm modules-app list` |
| [deployment.md](deployment.md) | деплой на чистый сервер и в Docker/compose: требования, переменные окружения, порядок запуска, проверка `/health` и `/ready` |
| [backup.md](backup.md) | резервные копии: расписание, хранение, ротация, шифрование, CLI, REST `/api/backups`, MCP `backup_*`, проверка восстановления, PostgreSQL |
| [api.md](api.md) | HTTP API: аутентификация, заголовки трассировки, ошибки, health/ready, эндпоинты, бэкапы, фильтры записей, доменный слой CRM и очередь задач |
| [crm-domain.md](crm-domain.md) | доменный слой CRM: пакеты `crm_domain/`, контакты, компании, сделки, воронки и стейт-машина, задачи и напоминания, таймлайн и упоминания, фоновая очередь, мониторинг `/api/jobs` и `crm jobs` |
| [collections.md](collections.md) | коллекции, черновики, откат, версии, аудит, коды ошибок |
| [field-modules.md](field-modules.md) | модули полей: манифест, миграции, пример, добавление модуля |
| [mcp-tools.md](mcp-tools.md) | MCP-инструменты агента: режимы сервисного слоя, запуск, аутентификация, scopes, 140 инструментов, ресурсы и промпты; полный справочник — [MCP.md](../MCP.md) |
| [skill-package.md](skill-package.md) | skill-пакет агента: сборка, установка, проверка совместимости, коды ошибок |

Корневые документы: [README.md](../README.md), [ARCHITECTURE.md](../ARCHITECTURE.md), [STRUCTURE.md](../STRUCTURE.md), [MAP.md](../MAP.md). Общие правила для работы с репозиторием — в [AGENTS.md](../AGENTS.md).
