"""Auto-catalog of collections, fields and field modules generated from metadata."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..config import API_VERSION, CORE_VERSION
from ..context import AppContext
from ..models import utcnow
from ..security import Principal
from . import collections as collections_service


def build_catalog(session: Session, ctx: AppContext, principal: Principal) -> dict[str, Any]:
    registry = ctx.registry
    collections = []
    for collection in collections_service.list_collections(session, principal):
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
                    }
                    for field in sorted(collection.fields, key=lambda item: (item.order, item.key))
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
        lines.append("| Поле | Подпись | Тип | Обязательное | Порядок |")
        lines.append("| --- | --- | --- | --- | --- |")
        for field in collection["fields"]:
            lines.append(
                "| {key} | {label} | {type} | {required} | {order} |".format(
                    key=field["key"],
                    label=field["label"],
                    type=field["type"],
                    required="да" if field["required"] else "нет",
                    order=field["order"],
                ),
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
