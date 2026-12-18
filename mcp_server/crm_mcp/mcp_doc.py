from __future__ import annotations

from typing import Any

from mcp.types import Tool as MCPTool

from .registry import TOOL_SPECS, ToolSpec
from .version import SERVER_VERSION, SUPPORTED_CORE

COMMON_ERRORS = (
    "VALIDATION_ERROR",
    "NOT_FOUND",
    "forbidden_scope",
    "CORE_UNAVAILABLE",
    "VERSION_MISMATCH",
)


def _description_text(tool: MCPTool) -> str:
    return " ".join((tool.description or "").split())


def _type_label(prop: dict[str, Any]) -> str:
    raw_type = prop.get("type")
    if isinstance(raw_type, str):
        if raw_type == "array":
            item = prop.get("items")
            if isinstance(item, dict):
                item_type = item.get("type")
                if isinstance(item_type, str):
                    return f"array<{item_type}>"
            return "array"
        return raw_type
    any_of = prop.get("anyOf")
    if isinstance(any_of, list):
        labels: list[str] = []
        for item in any_of:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if isinstance(item_type, str) and item_type not in labels:
                labels.append(item_type)
            elif "items" in item:
                labels.append("array")
        if labels:
            return " | ".join(labels)
    if "enum" in prop:
        return "enum"
    return "any"


def _parameters_table(tool: MCPTool) -> str:
    schema = tool.inputSchema or {}
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict) or not properties:
        return "Параметры: нет."
    required_raw = schema.get("required")
    required = set(required_raw) if isinstance(required_raw, list) else set()
    lines = [
        "| Параметр | Тип | Обязательный | Описание |",
        "| --- | --- | --- | --- |",
    ]
    for name, raw in properties.items():
        prop = raw if isinstance(raw, dict) else {}
        description = str(prop.get("description") or "—").replace("|", "\\|")
        description = " ".join(description.split())
        lines.append(
            f"| `{name}` | `{_type_label(prop)}` | {'да' if name in required else 'нет'} | {description} |",
        )
    return "\n".join(lines)


def _tool_block(tool: MCPTool, spec: ToolSpec) -> str:
    scope = f"`{spec.scope}`" if spec.scope else "не требуется"
    errors = list(spec.errors)
    errors_text = ", ".join(f"`{code}`" for code in errors) if errors else "—"
    destructive = "да" if spec.destructive else "нет"
    return (
        f"## `{spec.name}`\n\n"
        f"{_description_text(tool)}\n\n"
        f"- Scope: {scope}\n"
        f"- Модуль: `{spec.module}`\n"
        f"- Деструктивный: {destructive}\n"
        f"- Ошибки: {errors_text}\n\n"
        f"{_parameters_table(tool)}\n"
    )


def render_mcp_markdown(tools: list[MCPTool]) -> str:
    registered = {tool.name for tool in tools}
    spec_names = {spec.name for spec in TOOL_SPECS}
    missing_registry = sorted(registered - spec_names)
    missing_tools = sorted(spec_names - registered)
    if missing_registry or missing_tools:
        raise ValueError(
            "Реестр инструментов расходится с сервером: "
            f"без описания {missing_registry}, не зарегистрированы {missing_tools}",
        )
    by_name = {tool.name: tool for tool in tools}
    common = ", ".join(f"`{code}`" for code in COMMON_ERRORS)
    blocks = [
        "# MCP-инструменты ЦРМ\n\n",
        f"Документ сгенерирован `crm-mcp docs generate` из реестра инструментов "
        f"`mcp_server/crm_mcp/registry.py`. Версия сервера `{SERVER_VERSION}`, "
        f"поддерживаемый диапазон ядра `{SUPPORTED_CORE}`.\n\n",
        "## Режимы работы\n\n",
        "Режим задаёт `CRM_MCP_MODE`: `http` (по умолчанию, сервисы ядра вызываются через "
        "`CRM_CORE_URL`) или `embedded` (сервисы `crm_core` вызываются в процессе с ключом "
        "агента и его scopes). Оба режима реализуют один интерфейс `CrmService` и дают "
        "согласованный результат.\n\n",
        "## Аутентификация и scopes\n\n",
        "Входящие запросы принимают `X-CRM-Agent-Key`, `Authorization: Bearer` или `X-API-Key`. "
        "Ключ агента ограничен scopes: `records:read:<collection|*>`, "
        "`records:write:<collection|*>`, `records:delete:<collection|*>`, `schema:read`, "
        "`schema:draft`, `schema:apply`, `audit:read`, `admin:*`. Инструменты вне scope скрыты "
        "из `tools/list` и отклоняются при вызове с ошибкой `forbidden_scope` и "
        "`details.required_scope`; состав прав и скрытые инструменты возвращает `capabilities`.\n\n",
        "## Пагинация\n\n",
        "Все списки используют курсор `cursor` (значение `next_cursor` предыдущего ответа) и "
        "`limit` без `offset`. Ответы содержат `items`, `total`, `limit`, `next_cursor`.\n\n",
        "## Общие ошибки\n\n",
        f"Каждый инструмент возвращает ошибки в конверте "
        f"`{{\"error\": {{\"code\", \"message\", \"details\"}}}}`; общие коды: {common}. "
        "Доменные коды ядра (`CONFIRMATION_REQUIRED`, `IDEMPOTENCY_CONFLICT`, `MODULE_REJECTED`, "
        "`VERSION_CONFLICT` и другие) передаются как есть. Ошибки формата аргументов также "
        "приходят как `VALIDATION_ERROR`.\n\n",
        "## Инструменты\n\n",
    ]
    for spec in TOOL_SPECS:
        blocks.append(_tool_block(by_name[spec.name], spec))
        blocks.append("\n")
    return "".join(blocks).rstrip() + "\n"
