from __future__ import annotations

import json
from typing import Any

FRONTMATTER_DESCRIPTION = (
    "Работа с data-driven ЦРМ через MCP: осмотр проекта и модели данных, изменения схемы только "
    "через черновик, preview и apply, записи, меню, права, модули полей и проверка совместимости "
    "skill-пакета."
)

ERROR_GUIDE: tuple[tuple[str, str], ...] = (
    (
        "VALIDATION_ERROR",
        "Исправьте параметры или операции по `details` и повторите; данные не изменены.",
    ),
    (
        "NOT_FOUND",
        "Перечитайте каталог (`list_collections`, `get_navigation`): объект удалён или slug неверен.",
    ),
    ("NAME_CONFLICT", "Имя коллекции или поля занято: выберите другое или измените существующее."),
    (
        "VERSION_CONFLICT",
        "Схема изменилась параллельно: перечитайте `get_collection_schema` и создайте новый черновик "
        "с новым `base_version`.",
    ),
    (
        "CONFIRMATION_REQUIRED",
        "Покажите человеку предупреждения и при явном согласии повторите "
        "`apply_draft(confirm_destructive=true)`.",
    ),
    (
        "IDEMPOTENCY_CONFLICT",
        "Тот же `idempotency_key` отправлен с другим payload: используйте новый ключ.",
    ),
    (
        "MODULE_REJECTED",
        "Модуль поля отклонён: проверьте `list_modules`, доверие `trust_module(confirm=true)` "
        "и `register_module(confirm=true)`.",
    ),
    (
        "forbidden_scope",
        "Ключу агента не хватает scope: посмотрите `whoami()`, запросите нужный scope из `details` "
        "или попросите выпустить ключ с ним; данные не изменены.",
    ),
    (
        "MODULE_DISABLED",
        "Инструмент скрыт конфигурацией `CRM_MCP_DISABLED_MODULES`: включите модуль или "
        "используйте доступные инструменты из `capabilities()`.",
    ),
    (
        "CONFIG_ERROR",
        "Инструмент отсутствует в реестре или не зарегистрирован: проверьте версию сервера "
        "и `capabilities()`.",
    ),
    (
        "CORE_ERROR",
        "Ядро вернуло неожиданный ответ: повторите запрос и проверьте логи ядра.",
    ),
    (
        "TOO_MANY_ATTEMPTS",
        "Вход временно заблокирован после неудачных попыток: подождите `retry_after_seconds` "
        "или попросите сброс пароля.",
    ),
    (
        "VERSION_MISMATCH",
        "Версия ядра вне поддерживаемого диапазона: остановитесь, обновите сервер MCP или ядро "
        "и пересоберите skill-пакет.",
    ),
    ("CORE_UNAVAILABLE", "Ядро недоступно: проверьте `GET /health`, сеть и `CRM_CORE_URL`."),
    (
        "ATTACHMENT_TYPE_NOT_ALLOWED",
        "Тип или расширение вложения не из белого списка: загрузите pdf, png, jpeg, gif, webp, "
        "txt, csv или xlsx.",
    ),
    (
        "ATTACHMENT_CONTENT_MISMATCH",
        "Содержимое файла не совпадает с заявленным типом: проверьте сигнатуру файла и content_type.",
    ),
    (
        "INVALID_ATTACHMENT_LINK",
        "Подписанная ссылка на вложение неверна или истекла: создайте новую через "
        "create_attachment_download_link.",
    ),
    ("IMPORT_FAILED", "Импорт не выполнен: проверьте построчный отчёт errors и маппинг колонок."),
    (
        "WEBHOOK_URL_BLOCKED",
        "Адрес вебхука запрещён: только http(s) и публичные адреса; для dev включите "
        "CRM_WEBHOOK_ALLOW_PRIVATE.",
    ),
    ("MERGE_CONFLICT", "Записи нельзя объединить: проверьте, что обе активны, не слиты и одного тенанта."),
    (
        "SKILL_VERSION_MISMATCH",
        "Пакет не совместим с сервером или ядром: переустановите пакет "
        "(`crm-mcp skill install --agent ...`).",
    ),
)


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned
    return "—"


def _tool_lines(manifest: dict[str, Any]) -> str:
    return "\n".join(
        f"- `{tool['name']}` — {_first_line(tool.get('description', ''))}" for tool in manifest["tools"]
    )


def _module_lines(manifest: dict[str, Any]) -> str:
    modules = manifest["field_modules"]
    if not modules:
        return "- модули полей не зарегистрированы"
    return "\n".join(
        f"- `{item['name']}` {item.get('version') or '—'} · {item.get('status') or '—'} · "
        f"{item.get('input_component') or '—'}"
        for item in modules
    )


def skill_markdown(manifest: dict[str, Any]) -> str:
    mcp = manifest["mcp"]
    tools = manifest["tools"]
    active_modules = [item for item in manifest["field_modules"] if item.get("status") == "active"]
    error_rows = "\n".join(f"| `{code}` | {advice} |" for code, advice in ERROR_GUIDE)
    return f"""---
name: {manifest['skill_name']}
description: "{FRONTMATTER_DESCRIPTION}"
---

# CRM-агент: работа с ЦРМ через MCP

Пакет собран из метаданных: skill `{manifest['skill_version']}`, ядро `{manifest['core_version']}`,
совместимый диапазон ядра `{manifest['supported_core']}`.

MCP-сервер: `{mcp['server']}` {mcp['server_version']} · транспорт `{mcp['transport']}` · `{mcp['url']}`.
Режим сервисного слоя задаёт `CRM_MCP_MODE`: `http` (по умолчанию, вызовы по `CRM_CORE_URL`) или
`embedded` (сервисы `crm_core` вызываются в процессе с ключом агента и его scopes). Оба режима
реализуют один интерфейс `CrmService`.
Ключ передаётся заголовком `{mcp['api_key_header']}` (или `Authorization: Bearer`, `X-API-Key`);
значение берётся из переменной окружения `{mcp['api_key_env']}` и никогда не записывается в файлы
пакета. Ключ агента ограничен `scopes`: `records:read:<collection|*>`, `records:write:<...>`,
`records:delete:<...>`, `schema:read`, `schema:draft`, `schema:apply`, `audit:read`, `admin:*`, доменные
`crm:<contacts|companies|pipelines|deals|tasks|timeline|jobs|attachments|imports|dedup|webhooks|automations>(:read|:write)`
и `crm:reports:read`.
Перечень прав ключа возвращает `whoami()`; вызов вне scope даёт ошибку `forbidden_scope` с
`details.required_scope`. Ключ `CRM_MCP_API_KEY` после инициализации — системный legacy-ключ с явным
набором прав агента, а не суперадминистратор.

## С чего начать

1. Проверьте сервер: `GET /health` (без ключа) — `status: ok` означает, что ядро доступно и совместимо.
2. `capabilities()` — режим, версия, scopes ключа, доступные и скрытые инструменты с причинами.
3. `describe_project()` — версия ядра, коллекции, модули полей, настройки и правила.
4. `whoami()` — тип актора, `key_id` и `scopes` ключа.
5. Прочитайте ресурсы `crm://data-model` и `crm://safe-changes`, затем `list_modules()`.

## Изменения структуры — только через черновик

1. `generate_schema_from_text(prompt=...)` или `create_draft(operations=[...])` / `create_draft(raw=...)`.
2. `preview_draft(draft_id)` — изучите `classification` (`additive` / `destructive` / `invalid`),
   `diff`, `warnings`, `errors`; ошибки исправляйте через `edit_draft`.
3. `apply_draft(draft_id)` — данные меняются только здесь.
4. Проверьте результат: `get_collection_schema`, `get_navigation`, `list_records`.

Правила:

- `confirm_destructive=true` — только после явного согласия человека и показа предупреждений о потере
  данных; удаление коллекции, удаление поля, смена типа поля и замена коллекции деструктивны.
- `base_version` — версия схемы на момент черновика; параллельная правка даёт `VERSION_CONFLICT`,
  перечитайте схему и создайте новый черновик.
- `idempotency_key` — защита от дублей при повторных вызовах.
- Откат: `list_versions(slug)` → `rollback_collection(slug, version)` → `apply_draft`; схема и
  значения полей восстанавливаются из снапшота данных версии, если он есть.
- Пункт меню добавляйте отдельно `upsert_menu_item`, чтобы раздел появился в левом меню.

## Записи

`list_records(slug, filters=["amount:gte:1000"], q=..., sort="-created_at", cursor=None, limit=50)` —
фильтры в формате `key:op:value` (`eq`, `ne`, `contains`, `gt`, `gte`, `lt`, `lte`). Все списки
используют курсор `cursor` из `next_cursor` предыдущего ответа, без `offset`.
Создание и изменение: `create_record`, `update_record` (поддерживают `idempotency_key`; повтор с тем
же ключом и аргументами возвращает первый результат, с другими аргументами — `IDEMPOTENCY_CONFLICT`).
Мягкое удаление `delete_record` и окончательное `purge_record` требуют `confirm=true`; без него
`CONFIRMATION_REQUIRED`. Массовые операции: `bulk_create_records`, `bulk_update_records`,
`bulk_delete_records` с `mode=atomic` (всё или ничего) или `mode=partial` (отчёт по каждой записи).
Сквозной поиск `search_records` выполняется одним запросом по всем доступным или перечисленным
коллекциям с учётом прав, tenant и row-level правил; ответ содержит `items`, `collections`, `total`,
`limit` и `next_cursor`.

## Ошибки и что делать

| Код | Действие |
|---|---|
{error_rows}

## Проверка совместимости пакета

Вызовите tool `check_skill_compatibility(skill_version, core_version)`, передав значения из этого
`manifest.json`. Совместимо, если совпадает major (при major `0` — ещё и minor) для `skill_version`
против версии MCP-сервера и `core_version` против версии ядра, а ядро попадает в
`{manifest['supported_core']}`. При несовместимости tool вернёт ошибку `SKILL_VERSION_MISMATCH`
с деталями `{{skill, server, core}}`.

## Инструменты ({len(tools)})

{_tool_lines(manifest)}

Полные схемы параметров — в `reference/tools.md`.

## Модули полей ({len(active_modules)} активных)

{_module_lines(manifest)}

Конфигурации модулей и их `config_schema` — через `list_modules()` и `reference/field-modules.md`.
Модули загружаются только из allowlist путей, их `module.py` проверяется AST (запрещены опасные
импорты и встроенные функции) и исполняется в ограниченных `__builtins__`. Новый или изменённый
модуль получает статус `untrusted_changed` и не исполняется до `trust_module(name, confirm=true)`.

## Подключение MCP

- Claude Code: `mcp/claude-code/.mcp.json` — ключ подставляется из `${{CRM_MCP_API_KEY}}`.
- Codex: `mcp/codex/config.toml` — `bearer_token_env_var = "CRM_MCP_API_KEY"`.
"""


def tools_markdown(manifest: dict[str, Any]) -> str:
    header = (
        "# Инструменты MCP-сервера ЦРМ\n\n"
        f"Всего инструментов: {len(manifest['tools'])}. Skill `{manifest['skill_version']}`, "
        f"сервер `{manifest['mcp']['server']}` {manifest['mcp']['server_version']}, "
        f"ядро `{manifest['core_version']}`.\n\n"
        "Схемы параметров сгенерированы из MCP-сервера в момент сборки пакета.\n"
    )
    blocks = []
    for tool in manifest["tools"]:
        schema = json.dumps(tool.get("input_schema") or {}, ensure_ascii=False, indent=2, sort_keys=True)
        blocks.append(
            f"## `{tool['name']}`\n\n{tool.get('description') or '—'}\n\n```json\n{schema}\n```\n",
        )
    return header + "\n" + "\n".join(blocks)


def field_modules_markdown(manifest: dict[str, Any]) -> str:
    modules = manifest["field_modules"]
    active = [item for item in modules if item.get("status") == "active"]
    rejected = [item for item in modules if item.get("status") != "active"]
    rows = "\n".join(
        "| {name} | {version} | {status} | {component} |".format(
            name=item.get("name") or "—",
            version=item.get("version") or "—",
            status=item.get("status") or "—",
            component=item.get("input_component") or "—",
        )
        for item in modules
    )
    table = "| Модуль | Версия | Статус | Компонент ввода |\n| --- | --- | --- | --- |\n" + rows
    return f"""# Модули полей

Пакет skill `{manifest['skill_version']}`, ядро `{manifest['core_version']}`.
Активных модулей: {len(active)}, отклонённых: {len(rejected)}.

{table}

## Как пользоваться

- Тип поля в операциях `create_collection` / `add_field` — это имя модуля из таблицы выше.
- Полные манифесты, `config_schema` и `value_schema` отдаёт tool `list_modules()`.
- Новый модуль: положите каталог в `field_modules/`, выполните `rescan_modules(confirm=true)` или
  `register_module(name, confirm=true)`, подтвердите доверие `trust_module(name, confirm=true)` и
  пересоберите skill-пакет (`crm-mcp skill build`).
- SHA-256 `module.py` и `manifest.json` хранятся в `ModuleTrust`; изменение файлов требует
  повторного `trust_module(confirm=true)`.
- Отклонённый модуль не ломает систему: он попадает в `rejected` с причиной, а ядро продолжает
  работать с остальными модулями.
"""


def claude_code_config(manifest: dict[str, Any]) -> str:
    mcp = manifest["mcp"]
    payload = {
        "mcpServers": {
            mcp["server"]: {
                "type": "http",
                "url": mcp["url"],
                "headers": {mcp["api_key_header"]: "${" + mcp["api_key_env"] + "}"},
            },
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def codex_config(manifest: dict[str, Any]) -> str:
    mcp = manifest["mcp"]
    return (
        "# ~/.codex/config.toml — подключение MCP-сервера ЦРМ (skill crm-agent).\n"
        f"# Ключ берётся из переменной окружения {mcp['api_key_env']} и в файл не записывается.\n"
        f"[mcp_servers.{mcp['server']}]\n"
        f'url = "{mcp["url"]}"\n'
        f'bearer_token_env_var = "{mcp["api_key_env"]}"\n'
    )
