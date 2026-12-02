# MCP-инструменты

MCP-сервер агента — пакет `crm-mcp` в каталоге `mcp_server/` (версия `0.1.0`). Он работает поверх ядра ЦРМ по HTTP и не содержит бизнес-логики: все операции выполняются в ядре через черновики (`create → preview → apply | reject`).

Исходники: `mcp_server/crm_mcp/` — `tools/*.py` (инструменты), `resources.py`, `prompts.py`, `auth.py`, `config.py`, `errors.py`, `version.py`, `cli.py`, `app.py`, `core_client.py`.

## Запуск

Порядок старта: сначала ядро, затем MCP-сервер.

```bash
# 1. Ядро (см. docs/architecture.md)
cd backend
uv run uvicorn crm_core.main:app --reload         # http://127.0.0.1:8000

# 2. MCP-сервер (HTTP, streamable)
cd mcp_server
uv run crm-mcp serve                              # по умолчанию 127.0.0.1:8765, эндпоинт /mcp

# Вариант через stdio (для клиентов, которые запускают сервер процессом)
uv run crm-mcp serve --stdio

# Переопределение адреса
uv run crm-mcp serve --host 127.0.0.1 --port 8800

# Манифест инструментов без запуска сервера
uv run crm-mcp list-tools --json
```

Тесты: `cd mcp_server && uv run pytest`.

### Переменные окружения

Читаются из `.env` в корне репозитория (`mcp_server/crm_mcp/config.py`) или из окружения процесса.

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `CRM_MCP_API_KEY` | — (обязательна) | ключ агента, проверяется на входящих запросах и передаётся ядру в заголовке `X-CRM-Agent-Key` |
| `CRM_CORE_URL` | `http://127.0.0.1:8000` | адрес ядра ЦРМ |
| `CRM_MCP_HOST` | `127.0.0.1` | адрес, на котором слушает MCP-сервер |
| `CRM_MCP_PORT` | `8765` | порт MCP-сервера |

Если `CRM_MCP_API_KEY` не задана или пуста, `crm-mcp serve` выводит сообщение `Переменная CRM_MCP_API_KEY не задана или пуста: сервер MCP не может стартовать.` и завершается с кодом `2`. Ключ не записывается в логи.

## Аутентификация

Входящие запросы к MCP-эндпоинту принимаются при одном из заголовков (`auth.py`, `AgentKeyMiddleware`):

- `X-CRM-Agent-Key: <ключ>`;
- `Authorization: Bearer <ключ>`.

Заголовок `X-CRM-Agent-Key` проверяется первым. Сравнение ключа — постоянное по времени (`hmac.compare_digest`). При отсутствии или неверном ключе сервер отвечает `401` с кодом `UNAUTHORIZED`. Эндпоинт `/health` доступен без ключа.

```bash
curl -s http://127.0.0.1:8765/mcp \
  -H "X-CRM-Agent-Key: $CRM_MCP_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
```

Ключ, которым MCP-сервер обращается к ядру, — тот же `CRM_MCP_API_KEY`: ядро принимает его как ключ агента (см. [api.md](api.md#аутентификация)).

## Проверка состояния: `/health`

`GET /health` (без ключа) проверяет доступность ядра и совместимость его версии (`app.py`, `core_client.py::probe`).

- `200` и `"status": "ok"` — ядро доступно и его версия входит в `supported_core`;
- `503` и `"status": "degraded"` — ядро недоступно или несовместимо.

Тело ответа содержит `server` (`name`, `version`, `supported_core`) и `core` (`url`, `reachable`, `version`, `compatible`, `error`, `detail`).

```bash
curl -i http://127.0.0.1:8765/health
```

## Совместимость с ядром

Версия сервера — `0.1.0`; поддерживаемый диапазон ядра — `>=0.1.0,<0.2.0` (`version.py`, `SUPPORTED_CORE`). Версия ядра читается из `GET /api/meta` (поле `core_version`).

| Код | Когда возникает |
|---|---|
| `VERSION_MISMATCH` | версия ядра вне `supported_core`; инструменты возвращают эту ошибку, `/health` — `degraded` |
| `CORE_UNAVAILABLE` | ядро не отвечает по сети; инструменты возвращают эту ошибку, `/health` — `degraded` |

При старте `crm-mcp serve` проверяет ядро и пишет в лог предупреждение (недоступно) или ошибку (несовместимо), но сервер стартует в любом случае.

## Инструменты

Всего **42 инструмента** — список получен командой `uv run crm-mcp list-tools --json`. Ниже — назначение и ключевые параметры; полные JSON-схемы — в выводе этой команды.

Инструменты, которые меняют схему (`create_collection`, `update_collection`, `delete_collection`, `add_field`, `update_field`, `remove_field`, `set_view`, `upsert_menu_item`, `delete_menu_item`, `rollback_collection`, `create_draft`, `generate_schema_from_text`), возвращают черновик, а не применяют изменение. Применяются они через `apply_draft`.

### Коллекции и поля (`tools/collections.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_collections` | список коллекций: slug, название, версия схемы, поля | — |
| `get_collection_schema` | полная схема коллекции | `slug` |
| `create_collection` | черновик создания коллекции с полями | `slug`, `name`, `fields` (список `FieldInput`: `key`, `label`, `type`, `required`, `config`, `order`), `description`, `icon`, `view`, `idempotency_key`, `note` |
| `update_collection` | черновик изменения названия, описания, иконки или представления | `slug`, `name`, `description`, `icon`, `view` |
| `delete_collection` | черновик удаления коллекции (деструктивный) | `slug`, `idempotency_key`, `note` |
| `add_field` | черновик добавления поля | `slug`, поля `FieldInput` |
| `update_field` | черновик изменения поля (`label`, `type`, `required`, `config`, `order`) | `slug`, `key`, изменяемые атрибуты |
| `remove_field` | черновик удаления поля (деструктивный при наличии данных) | `slug`, `key` |

### Записи (`tools/records.py`)

Записи не проходят через черновик: создание, изменение и удаление выполняются сразу, значения валидируются модулями полей.

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_records` | записи с фильтрами, полнотекстовым поиском, сортировкой и пагинацией | `slug`, `filters` (строки `key:op:value`, `op` = `eq`/`ne`/`contains`/`gt`/`gte`/`lt`/`lte`), `q`, `sort` (ключи через запятую, `-` — по убыванию), `limit` (1–200, по умолчанию 50), `offset` |
| `get_record` | одна запись | `slug`, `record_id` |
| `create_record` | создать запись | `slug`, `data` |
| `update_record` | частично обновить запись | `slug`, `record_id`, `data` |
| `delete_record` | удалить запись; возвращает `{"deleted": true, ...}` | `slug`, `record_id` |
| `search_records` | поиск по одной или всем коллекциям; сводка по коллекциям с совпадениями | `query`, `collections` (слаги; по умолчанию все), `limit` (1–200, по умолчанию 20) |

### Представления и навигация (`tools/navigation.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `set_view` | черновик замены описания представления коллекции | `slug`, `view` (например, `{"kind": "table"}`) |
| `get_navigation` | меню, разделы и хлебные крошки из метаданных | — |
| `upsert_menu_item` | черновик создания или обновления пункта левого меню с привязкой к коллекции | `label`, `collection`, `icon`, `order`, `parent`, `menu_item_id` |
| `delete_menu_item` | черновик удаления пункта меню вместе с дочерними | `label` или `menu_item_id` |

### Модули полей (`tools/modules.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_modules` | реестр модулей: активные, отклонённые, версии | — |
| `rescan_modules` | пересканировать каталог `field_modules/` | — |
| `register_module` | зарегистрировать модуль по имени каталога | `name` |

### Пользователи и права (`tools/users.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `list_users` | пользователи и их права на разделы | — |
| `create_user` | создать пользователя; по умолчанию без прав на разделы | `email`, `password`, `display_name`, `is_superadmin` |
| `grant_access` | выдать доступ к разделу | `collection`, `user_id` или `email`, `can_read`, `can_write` |
| `revoke_access` | отозвать доступ к разделу | `collection`, `user_id` или `email` |

`grant_access` и `revoke_access` принимают `email` и сами находят пользователя через `GET /api/users`; если пользователя нет — `NOT_FOUND`.

### Черновики (`tools/drafts.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `create_draft` | создать черновик из операций или raw JSON, вернуть превью | ровно одно из `operations` / `raw`; `base_version`, `idempotency_key`, `note` |
| `list_drafts` | черновики, новые сверху | `status` (`pending`, `invalid`, `applied`, `rejected`), `limit`, `offset` |
| `get_draft` | черновик: операции, ошибки, статус, результат | `draft_id` |
| `preview_draft` | превью: классификация, diff, предупреждения, ошибки, будущая схема | `draft_id` |
| `edit_draft` | заменить операции или raw JSON и пересчитать превью | `draft_id`, `operations` или `raw`, `note` |
| `apply_draft` | применить черновик | `draft_id`, `confirm_destructive` (по умолчанию `false`) |
| `reject_draft` | отклонить черновик, данные не меняются | `draft_id`, `reason` |
| `generate_schema_from_text` | сгенерировать черновик коллекции по текстовому запросу | `prompt`, `idempotency_key` |

`edit_draft` без `operations`, `raw` и `note` возвращает `VALIDATION_ERROR`.

### Аудит, настройки, версии (`tools/audit.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `get_audit_log` | журнал аудита (только чтение) | `actor_type` (`agent`/`user`), `actor_id`, `operation`, `result` (`success`/`failure`), `target`, `since`, `until`, `limit`, `offset` |
| `get_settings` | настройки ядра, включая авторежим | — |
| `set_auto_mode` | включить или выключить авторежим | `enabled` |
| `list_versions` | версии схемы коллекции для истории и отката | `slug` |
| `rollback_collection` | черновик отката коллекции к версии | `slug`, `version` |

### Навигация по проекту (`tools/project.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `describe_project` | версия ядра, коллекции, модули, настройки и правила изменений | — |
| `search_docs` | поиск по строкам `AGENTS.md` и `docs/*.md` и по каталогу ядра | `query`, `limit` (1–100, по умолчанию 20) |
| `get_catalog` | автокаталог коллекций, полей и модулей | `markdown` (`false` — JSON, `true` — Markdown) |

`search_docs` читает файлы репозитория; если `docs/` отсутствует, возвращает совпадения только из `AGENTS.md` и каталога, без ошибки. При недоступности каталога ядра поле `catalog_error` содержит код ошибки.

### Совместимость skill-пакета (`tools/skill.py`)

| Инструмент | Назначение | Ключевые параметры |
|---|---|---|
| `check_skill_compatibility` | проверить совместимость skill-пакета с этим сервером MCP и ядром | `skill_version`, `core_version` — значения из `manifest.json` пакета |

Совместимо, если совпадает major-версия (при major `0` — ещё и minor): `skill_version` сравнивается с версией сервера, `core_version` — с версией ядра; ядро должно попадать в поддерживаемый диапазон. Несовместимость возвращает ошибку `SKILL_VERSION_MISMATCH` с деталями `{skill, server, core}`; недоступное ядро — `CORE_UNAVAILABLE`. Правила сборки, установки и проверки — в [skill-package.md](skill-package.md).

## Формат ответа на изменения

Инструменты, которые создают или применяют черновик, возвращают один и тот же объект (`tools/common.py::describe_draft`):

```json
{
  "applied": false,
  "draft": { "id": 12, "status": "pending", "...": "..." },
  "preview": { "classification": "additive", "diff": [], "warnings": [], "errors": [] },
  "result": null,
  "message": "Черновик подготовлен (аддитивные изменения). Проверьте превью и примените.",
  "next_steps": [
    "preview_draft(draft_id=12)",
    "apply_draft(draft_id=12)",
    "reject_draft(draft_id=12)"
  ]
}
```

- `applied` — `true`, если ядро применило черновик сразу (авторежим и аддитивное изменение); тогда `result` содержит итог, `preview` — `null`.
- `draft` — объект черновика из ядра.
- `preview` — превью; для `invalid` — с ошибками.
- `classification` — `additive`, `destructive` или `invalid`.
- `message` — подсказка для агента на языке ответа.
- `next_steps` — готовые вызовы инструментов. Для `destructive` следующий шаг — `apply_draft(draft_id=…, confirm_destructive=true)`; для `invalid` предлагаются `edit_draft` и `reject_draft`.

`apply_draft` возвращает `{"applied": true, "draft": …, "result": …, "message": …}` без `preview` и `next_steps`.

## Ошибки

Ошибки ядра передаются агенту как ошибки инструмента с тем же envelope, что и в HTTP API (`errors.py`, `raise_core_error`):

```json
{"error": {"code": "DRAFT_STATE_CONFLICT", "message": "…", "details": {}}}
```

Коды ядра — в [api.md](api.md) и [collections.md](collections.md). Собственные коды MCP-сервера:

| Код | Значение |
|---|---|
| `CORE_UNAVAILABLE` | ядро недоступно |
| `CORE_ERROR` | ядро вернуло ответ, не сопоставленный ошибке (например, не JSON или HTTP-ошибка без envelope) |
| `VERSION_MISMATCH` | версия ядра вне `supported_core` |
| `UNAUTHORIZED` | ключ агента не принят (HTTP `401`, на уровне транспорта) |

## Ресурсы

Ресурсы читаются через MCP `resources/read` (`resources.py`).

| URI | Тип | Содержимое |
|---|---|---|
| `crm://data-model` | `text/markdown` | модель данных: коллекции, поля, записи, черновики, конвейер изменений |
| `crm://modules` | `application/json` | реестр модулей полей из `GET /api/modules` |
| `crm://safe-changes` | `text/markdown` | правила безопасных изменений: аддитивные и деструктивные, подтверждение, версии, идемпотентность |
| `crm://catalog` | `text/markdown` | автокаталог ядра (`GET /api/catalog.md`) |
| `crm://collections/{slug}` | `application/json` | схема коллекции по slug (`GET /api/collections/{slug}`) |

## Промпты

Промпты (`prompts.py`) — готовые инструкции для агента:

- `build_crm_section(goal)` — сборка раздела: ориентировка (`describe_project`, `list_modules`) → черновик (`generate_schema_from_text` или `create_draft`, в том числе `upsert_menu_item` для пункта меню) → `preview_draft` → `apply_draft` → проверка через `get_collection_schema` и `get_navigation`;
- `safe_schema_change(change)` — изменение схемы с классификацией, подтверждением деструктивных операций, версиями и откатом.

## Типовой сценарий агента

Создание раздела из текстового описания:

1. `generate_schema_from_text(prompt="Клиенты: имя, телефон, статус")` — ядро возвращает черновик и превью.
2. `preview_draft(draft_id=…)` — проверить `classification`, `diff`, `warnings`, `errors`. При ошибках — `edit_draft(draft_id=…, operations=[…])`.
3. `apply_draft(draft_id=…)` — для деструктивных изменений добавить `confirm_destructive=true` после согласия пользователя.
4. `get_navigation()` — убедиться, что раздел появился в меню.
5. `create_record(slug="clients", data={…})` — добавить запись.

Проверка по сценарию — `mcp_server/tests/test_agent_scenario.py`.

## Связанные документы

- [api.md](api.md) — HTTP API ядра и аутентификация;
- [collections.md](collections.md) — черновики, подтверждение и коды ошибок;
- [field-modules.md](field-modules.md) — модули полей;
- [architecture.md](architecture.md) — запуск ядра и переменные окружения.
