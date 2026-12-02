"""MCP prompts guiding an agent through the CRM workflow."""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field


def register(mcp: FastMCP) -> None:
    @mcp.prompt(
        name="build_crm_section",
        title="Собрать раздел ЦРМ по запросу",
        description=(
            "Пайплайн сборки раздела: generate_schema_from_text или create_draft → "
            "preview_draft → apply_draft → проверка навигации"
        ),
    )
    def build_crm_section(
        goal: Annotated[str, Field(description="Что нужно собрать: раздел, поля, меню, поведение")],
    ) -> str:
        return (
            f"Собери раздел ЦРМ по запросу пользователя: {goal}\n\n"
            "1. Ориентировка: describe_project(), list_modules(); ресурсы crm://data-model и "
            "crm://safe-changes. Типы полей бери только из активных модулей реестра.\n"
            "2. Черновик: generate_schema_from_text(prompt='<уточнённый запрос>') или create_draft с "
            "операциями create_collection/add_field/upsert_menu_item. Для нового раздела добавь "
            "upsert_menu_item с тем же slug, чтобы раздел появился в левом меню.\n"
            "3. Проверка: preview_draft(draft_id). Изучи classification, diff, warnings и errors; "
            "ошибки исправляй через edit_draft(draft_id, operations=[...]).\n"
            "4. Применение: apply_draft(draft_id). Если classification = 'destructive' или ядро "
            "вернуло CONFIRMATION_REQUIRED, покажи пользователю предупреждения и вызови "
            "apply_draft(draft_id, confirm_destructive=true) только после явного согласия.\n"
            "5. Проверка результата: get_collection_schema(slug), get_navigation(), затем при "
            "необходимости create_record и list_records с фильтром key:op:value.\n"
            "6. Отчёт пользователю: какие поля и типы созданы, где раздел в меню, версия схемы и "
            "идентификатор черновика."
        )

    @mcp.prompt(
        name="safe_schema_change",
        title="Безопасное изменение схемы",
        description="Классификация изменения, подтверждение деструктивных операций, версии и откат",
    )
    def safe_schema_change(
        change: Annotated[str, Field(description="Опиши желаемое изменение схемы")],
    ) -> str:
        return (
            f"Выполни безопасное изменение схемы ЦРМ: {change}\n\n"
            "1. Прочитай текущее состояние: get_collection_schema(slug), list_collections(), "
            "describe_project(); правила — в ресурсе crm://safe-changes.\n"
            "2. Классифицируй изменение. Аддитивные (новая коллекция, новое или переименованное поле, "
            "подпись/конфиг без смены типа, представление, меню, права) применяются без потери данных. "
            "Деструктивные (удаление коллекции, удаление поля с данными, смена типа поля, замена "
            "коллекции с занятым slug) требуют подтверждения.\n"
            "3. Создай черновик (create_draft с base_version текущей схемы или без него), проверь "
            "preview_draft: classification, diff, warnings, errors.\n"
            "4. Для деструктивных изменений предупреди о потере данных и применяй только с "
            "apply_draft(confirm_destructive=true) после согласия пользователя.\n"
            "5. При VERSION_CONFLICT перечитай схему и создай новый черновик. История и откат: "
            "list_versions(slug) и rollback_collection(slug, version) → apply_draft."
        )
