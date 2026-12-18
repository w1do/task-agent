from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import API_VERSION, CORE_VERSION
from ..context import AppContext
from ..models import utcnow
from ..security import Principal
from . import access, relations
from . import collections as collections_service


async def build_catalog(session: AsyncSession, ctx: AppContext, principal: Principal) -> dict[str, Any]:
    registry = ctx.registry
    collections = []
    for collection in await collections_service.list_collections(session, principal):
        allowed_fields = await access.allowed_fields(
            session,
            principal,
            collection,
            write=False,
        )
        collections.append(
            {
                "slug": collection.slug,
                "name": collection.name,
                "description": collection.description,
                "icon": collection.icon,
                "schema_version": collection.schema_version,
                "fields": [
                    {
                        "key": field.key,
                        "label": field.label,
                        "type": field.type,
                        "required": field.required,
                        "order": field.order,
                        "config": field.config or {},
                        "ui_schema": registry.ui_schema(field.type, field.config or {}),
                        "read_only": field.type in relations.READ_ONLY_TYPES,
                    }
                    for field in sorted(collection.fields, key=lambda item: (item.order, item.key))
                    if allowed_fields is None or field.key in allowed_fields
                ],
            },
        )
    modules = []
    for module in registry.all_modules():
        entry: dict[str, Any] = {
            "name": module.name,
            "version": module.version,
            "title": module.title,
            "status": module.status,
            "error": module.error,
        }
        if module.manifest is not None:
            entry.update(
                {
                    "description": module.manifest.description,
                    "input_component": module.manifest.input_component,
                    "core_compat": module.manifest.core_compat,
                    "config_schema": module.manifest.config_schema,
                    "value_schema": module.manifest.value_schema,
                    "ui_schema": (
                        module.manifest.ui_schema.model_dump()
                        if module.manifest.ui_schema is not None
                        else None
                    ),
                },
            )
        modules.append(entry)
    return {
        "core_version": CORE_VERSION,
        "api_version": API_VERSION,
        "generated_at": utcnow().isoformat(timespec="seconds"),
        "collections": collections,
        "modules": modules,
        "counts": {
            "collections": len(collections),
            "modules": len([item for item in modules if item["status"] == "active"]),
        },
    }


def render_markdown(catalog: dict[str, Any]) -> str:
    lines = [
        "# Каталог ЦРМ",
        "",
        f"Ядро: {catalog['core_version']} · API: {catalog['api_version']} · "
        f"Сгенерировано: {catalog['generated_at']}",
        "",
        "## Модули полей",
        "",
        "| Модуль | Версия | Заголовок | Компонент ввода | Статус |",
        "| --- | --- | --- | --- | --- |",
    ]
    for module in catalog["modules"]:
        lines.append(
            "| {name} | {version} | {title} | {component} | {status} |".format(
                name=module["name"],
                version=module.get("version") or "—",
                title=module.get("title") or "—",
                component=module.get("input_component") or "—",
                status=module["status"],
            ),
        )
    lines.extend(["", "## Коллекции", ""])
    if not catalog["collections"]:
        lines.append("Коллекции ещё не созданы.")
    for collection in catalog["collections"]:
        lines.append(f"### {collection['name']} (`{collection['slug']}`)")
        lines.append("")
        if collection.get("description"):
            lines.append(collection["description"])
            lines.append("")
        lines.append(f"Версия схемы: {collection['schema_version']}")
        lines.append("")
        lines.append(
            "| Поле | Подпись | Тип | Виджет | Обязательное | Порядок | Настройки |",
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for field in collection["fields"]:
            settings = field.get("config") or {}
            settings_text = ", ".join(
                f"{key}={value}" for key, value in sorted(settings.items())
            ) or "—"
            ui_schema = field.get("ui_schema") or {}
            lines.append(
                "| {key} | {label} | {type} | {widget} | {required} | {order} | {settings} |".format(
                    key=field["key"],
                    label=field["label"],
                    type=field["type"],
                    widget=ui_schema.get("widget") or "—",
                    required="да" if field["required"] else "нет",
                    order=field["order"],
                    settings=settings_text,
                ),
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
