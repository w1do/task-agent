from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import ValidationError
from ..models import Collection
from ..security import Principal
from . import access, aggregations, record_indexes
from . import records as records_service
from . import views as views_service

MAX_COLUMNS = 200


def _field_for_group(
    ctx: AppContext,
    collection: Collection,
    group_by: str,
    allowed_read: set[str] | None,
) -> Any:
    fields_by_key = {field.key: field for field in collection.fields}
    field = fields_by_key.get(group_by)
    if field is None:
        raise ValidationError(
            f"Неизвестное поле группировки «{group_by}»",
            details={"field": group_by, "available": sorted(fields_by_key)},
        )
    if allowed_read is not None and group_by not in allowed_read:
        raise ValidationError(
            f"Поле «{group_by}» скрыто правами доступа",
            details={"field": group_by, "code": "field_forbidden"},
        )
    if not views_service.is_groupable(ctx.registry, field):
        raise ValidationError(
            f"Поле «{group_by}» не подходит для группировки",
            details={
                "field": group_by,
                "type": field.type,
                "code": "not_groupable",
            },
        )
    return field


def _options(ui_schema: dict[str, Any], config: dict[str, Any]) -> list[dict[str, Any]]:
    raw = ui_schema.get("props", {}).get("options")
    if not isinstance(raw, list):
        raw = config.get("options")
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and "value" in item:
            result.append(item)
    return result


def _column_value_order(
    options: list[dict[str, Any]],
    counts: dict[Any, int],
) -> list[Any]:
    ordered: list[Any] = []
    seen: set[Any] = set()
    for option in options:
        value = option.get("value")
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    extra = [
        key
        for key in counts
        if key not in seen and key is not None
    ]
    for key in sorted(extra, key=lambda item: (str(type(item)), str(item))):
        seen.add(key)
        ordered.append(key)
    if None in counts and None not in seen:
        ordered.append(None)
    return ordered


def _label_for(value: Any, options: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    for option in options:
        if option.get("value") == value:
            label = option.get("label")
            color = option.get("color")
            return (
                str(label) if label is not None else str(value),
                str(color) if color is not None else None,
            )
    if value is None:
        return None, None
    return str(value), None


def _group_condition(
    ctx: AppContext,
    session: AsyncSession,
    group_field: Any,
    value: Any,
) -> Any:
    numeric = record_indexes.is_numeric_field(ctx.registry, group_field.type)
    expression = record_indexes.json_value_expression(
        record_indexes.dialect_name(session),
        group_field.key,
        numeric=numeric,
        indexed=record_indexes.is_indexed(group_field.config),
    )
    if value is None:
        return expression.is_(None)
    return expression == value


def _select_column_key(
    columns: list[dict[str, Any]],
    column: str,
) -> Any:
    available: list[Any] = []
    for entry in columns:
        value = entry["value"]
        if value is None:
            if column == "":
                return None
            available.append("")
            continue
        if str(value) == column:
            return value
        available.append(value)
    raise ValidationError(
        f"Колонка «{column}» не найдена",
        details={"column": column, "available": available},
    )


async def build_board(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    *,
    group_by: str,
    filters: list[str] | None = None,
    query: str | None = None,
    sort: str | None = None,
    column: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    include: list[str] | None = None,
) -> dict[str, Any]:
    await access.require_read(session, ctx, principal, collection, operation="board.read")
    limit = min(max(limit, 1), records_service.MAX_LIMIT)
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    group_field = _field_for_group(ctx, collection, group_by, allowed_read)
    if cursor is not None and column is None:
        raise ValidationError(
            "Курсор колонки требует параметра column",
            details={"cursor": cursor},
        )
    aggregate = await aggregations.aggregate_records(
        session,
        ctx.registry,
        collection,
        metrics=["count"],
        group_by=group_by,
        filters=filters,
        query=query,
        ctx=ctx,
        principal=principal,
    )
    counts: dict[Any, int] = {}
    for group in aggregate.get("groups", []):
        metrics = group.get("metrics") or {}
        counts[group.get("key")] = int(metrics.get("count") or 0)
    ui_schema = ctx.registry.ui_schema(group_field.type, group_field.config or {})
    options = _options(ui_schema, group_field.config or {})
    values = _column_value_order(options, counts)
    if len(values) > MAX_COLUMNS:
        raise ValidationError(
            "Слишком много колонок представления",
            details={"columns": len(values), "max": MAX_COLUMNS},
        )
    selected_values = values
    if column is not None:
        selected_values = [_select_column_key(
            [
                {"value": value}
                for value in values
            ],
            column,
        )]
    columns: list[dict[str, Any]] = []
    for value in selected_values:
        label, color = _label_for(value, options)
        if counts.get(value, 0) == 0 and value not in counts:
            items: list[dict[str, Any]] = []
            upcoming: str | None = None
        else:
            rows, _total, upcoming = await records_service.list_records(
                session,
                ctx.registry,
                collection,
                filters=filters,
                query=query,
                sort=sort,
                cursor=cursor if column is not None else None,
                limit=limit,
                trash=False,
                ctx=ctx,
                principal=principal,
                extra_conditions=[_group_condition(ctx, session, group_field, value)],
            )
            items = await records_service.serialize_records(
                session,
                ctx,
                collection,
                rows,
                include=include,
                principal=principal,
            )
        columns.append(
            {
                "value": value,
                "label": label,
                "color": color,
                "count": int(counts.get(value, 0)),
                "items": items,
                "next_cursor": upcoming,
            },
        )
    return {
        "collection": collection.slug,
        "group_by": group_by,
        "field": {
            "key": group_field.key,
            "label": group_field.label,
            "type": group_field.type,
            "config": group_field.config or {},
            "ui_schema": ui_schema,
        },
        "columns": columns,
        "total": int((aggregate.get("metrics") or {}).get("count") or 0),
        "limit": limit,
    }
