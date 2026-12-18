from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import ValidationError
from ..fields.registry import ModuleRegistry
from ..models import Collection, Record
from ..security import Principal
from . import access, record_indexes, relations
from . import records as records_service

AGGREGATE_FUNCTIONS = frozenset({"count", "sum", "avg", "min", "max"})
DATE_BUCKETS = {"day": 10, "month": 7}


@dataclass(frozen=True)
class MetricSpec:
    token: str
    function: str
    field: str | None


@dataclass(frozen=True)
class AggregateRequest:
    metrics: list[MetricSpec]
    group_by: str | None
    bucket: str | None
    filters: list[str]
    query: str | None


def _normalize_number(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def parse_metric(raw: str) -> MetricSpec:
    token = raw.strip()
    if not token:
        raise ValidationError("Пустая метрика агрегации", details={"metric": raw})
    function = token
    field: str | None = None
    if ":" in token:
        function, _, field = token.partition(":")
    elif "(" in token and token.endswith(")"):
        function, _, rest = token.partition("(")
        field = rest[:-1]
    function = function.strip()
    field = field.strip() if field is not None and field.strip() else None
    if function not in AGGREGATE_FUNCTIONS:
        raise ValidationError(
            f"Неподдерживаемая функция агрегации «{function}»",
            details={"metric": raw, "available": sorted(AGGREGATE_FUNCTIONS)},
        )
    if function != "count" and field is None:
        raise ValidationError(
            f"Для агрегации «{function}» нужно указать поле",
            details={"metric": raw},
        )
    normalized = function if field is None else f"{function}:{field}"
    return MetricSpec(normalized, function, field)


def parse_metrics(values: list[str] | None) -> list[MetricSpec]:
    if not values:
        return [MetricSpec("count", "count", None)]
    metrics: list[MetricSpec] = []
    for raw in values:
        for token in raw.split(","):
            if token.strip():
                metrics.append(parse_metric(token))
    if not metrics:
        return [MetricSpec("count", "count", None)]
    return metrics


def _metric_field(
    spec: MetricSpec,
    fields_by_key: dict[str, Any],
    registry: ModuleRegistry,
    *,
    group_by: str | None,
) -> Any:
    if spec.field is None:
        return None
    field = fields_by_key.get(spec.field)
    if field is None:
        raise ValidationError(
            f"Неизвестное поле метрики «{spec.field}»",
            details={
                "metric": spec.token,
                "field": spec.field,
                "available": sorted(fields_by_key),
            },
        )
    if (
        spec.function in {"sum", "avg"}
        and field.type not in relations.READ_ONLY_TYPES
        and not record_indexes.is_numeric_field(registry, field.type)
    ):
        raise ValidationError(
            f"Агрегация «{spec.function}» требует числовое поле",
            details={
                "metric": spec.token,
                "field": spec.field,
                "type": field.type,
                "group_by": group_by,
            },
        )
    return field


def _sql_expression(session: AsyncSession, registry: ModuleRegistry, field: Any) -> Any:
    numeric = record_indexes.is_numeric_field(registry, field.type)
    return record_indexes.json_value_expression(
        record_indexes.dialect_name(session),
        field.key,
        numeric=numeric,
        indexed=record_indexes.is_indexed(field.config),
    )


def _metric_column(session: AsyncSession, registry: ModuleRegistry, spec: MetricSpec, field: Any) -> Any:
    if spec.function == "count":
        if field is None:
            return func.count(Record.id)
        return func.count(_sql_expression(session, registry, field))
    expression = _sql_expression(session, registry, field)
    if spec.function == "sum":
        return func.sum(expression)
    if spec.function == "avg":
        return func.avg(expression)
    if spec.function == "min":
        return func.min(expression)
    return func.max(expression)


def _python_metric_values(
    rows: list[Record],
    computed: dict[int, dict[str, Any]],
    metrics: list[MetricSpec],
) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for spec in metrics:
        if spec.field is None:
            values[spec.token] = len(rows)
            continue
        raw_values = [
            computed.get(row.id, {}).get(spec.field)
            if spec.field in computed.get(row.id, {})
            else (row.data or {}).get(spec.field)
            for row in rows
        ]
        present = [value for value in raw_values if value is not None]
        if spec.function == "count":
            values[spec.token] = len(present)
        elif spec.function == "sum":
            numbers = [
                value
                for value in present
                if isinstance(value, (int, float)) and not isinstance(value, bool)
            ]
            values[spec.token] = _normalize_number(sum(numbers)) if numbers else None
        elif spec.function == "avg":
            numbers = [
                value
                for value in present
                if isinstance(value, (int, float)) and not isinstance(value, bool)
            ]
            values[spec.token] = sum(numbers) / len(numbers) if numbers else None
        elif spec.function == "min":
            values[spec.token] = min(present) if present else None
        else:
            values[spec.token] = max(present) if present else None
    return values


def _group_value(value: Any, bucket: str | None) -> Any:
    if bucket is not None:
        if value is None:
            return None
        return str(value)[: DATE_BUCKETS[bucket]]
    if isinstance(value, (dict, list)):
        return str(value)
    return value


def _python_groups(
    rows: list[Record],
    computed: dict[int, dict[str, Any]],
    metrics: list[MetricSpec],
    group_by: str,
    bucket: str | None,
    group_is_computed: bool,
) -> list[dict[str, Any]]:
    buckets: dict[Any, list[Record]] = {}
    for row in rows:
        if group_is_computed:
            raw = computed.get(row.id, {}).get(group_by)
        else:
            raw = (row.data or {}).get(group_by)
        key = _group_value(raw, bucket)
        buckets.setdefault(key, []).append(row)
    groups: list[dict[str, Any]] = []
    for key in sorted(buckets, key=lambda item: (item is None, str(item))):
        groups.append(
            {
                "key": key,
                "metrics": _python_metric_values(buckets[key], computed, metrics),
            },
        )
    return groups


async def aggregate_records(
    session: AsyncSession,
    registry: ModuleRegistry,
    collection: Collection,
    *,
    metrics: list[str] | None = None,
    group_by: str | None = None,
    bucket: str | None = None,
    filters: list[str] | None = None,
    query: str | None = None,
    ctx: AppContext | None = None,
    principal: Principal | None = None,
) -> dict[str, Any]:
    fields_by_key = {field.key: field for field in collection.fields}
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    records_service._check_hidden_filter_keys(filters, None, fields_by_key, allowed_read)
    metric_specs = parse_metrics(metrics)
    metric_fields = [
        _metric_field(spec, fields_by_key, registry, group_by=group_by)
        for spec in metric_specs
    ]
    group_field: Any = None
    if group_by is not None:
        group_field = fields_by_key.get(group_by)
        if group_field is None:
            raise ValidationError(
                f"Неизвестное поле группировки «{group_by}»",
                details={"field": group_by, "available": sorted(fields_by_key)},
            )
    if allowed_read is not None:
        hidden_metrics = [
            spec.field
            for spec in metric_specs
            if spec.field is not None
            and spec.field in fields_by_key
            and spec.field not in allowed_read
        ]
        if hidden_metrics:
            raise ValidationError(
                "Поле метрики скрыто правами доступа",
                details={"fields": hidden_metrics, "code": "field_forbidden"},
            )
        if group_by is not None and group_by in fields_by_key and group_by not in allowed_read:
            raise ValidationError(
                f"Поле «{group_by}» скрыто правами доступа",
                details={"field": group_by, "code": "field_forbidden"},
            )
    if bucket is not None:
        if bucket not in DATE_BUCKETS:
            raise ValidationError(
                f"Неподдерживаемый интервал дат «{bucket}»",
                details={"bucket": bucket, "available": sorted(DATE_BUCKETS)},
            )
        if group_field is None:
            raise ValidationError(
                "Интервал дат требует group_by",
                details={"bucket": bucket},
            )
        if not record_indexes.is_date_field(registry, group_field.type):
            raise ValidationError(
                f"Поле «{group_by}» не является датой",
                details={"field": group_by, "type": group_field.type},
            )

    conditions: list[Any] = [
        Record.collection_id == collection.id,
        Record.deleted_at.is_(None),
    ]
    row_groups = await access.row_rule_groups(session, principal, collection, write=False)
    if row_groups is not None:
        conditions.append(
            records_service._row_groups_condition(
                session,
                registry,
                fields_by_key,
                row_groups,
                principal,
            ),
        )
    read_filters: list[tuple[str, str, str]] = []
    for raw_filter in filters or []:
        key, operator, value = records_service._parse_filter_parts(raw_filter)
        field = fields_by_key.get(key)
        if field is not None and field.type in relations.READ_ONLY_TYPES:
            if operator not in records_service.FILTER_OPERATORS:
                raise ValidationError(
                    f"Неподдерживаемая операция фильтра «{operator}»",
                    details={
                        "operator": operator,
                        "available": sorted(records_service.FILTER_OPERATORS),
                    },
                )
            read_filters.append((key, operator, value))
            continue
        conditions.append(
            records_service._filter_condition(session, registry, fields_by_key, raw_filter),
        )
    if query:
        search_config = ctx.settings.search_config if ctx is not None else "russian"
        conditions.append(records_service._search_condition(session, query, search_config))

    computed_metric = any(
        field is not None and field.type in relations.READ_ONLY_TYPES
        for field in metric_fields
    )
    computed_group = group_field is not None and group_field.type in relations.READ_ONLY_TYPES
    if read_filters or computed_metric or computed_group:
        if ctx is None:
            raise ValidationError(
                "Агрегация по вычисляемым связям требует контекст приложения",
                details={},
            )
        rows = list(
            (await session.scalars(
                select(Record).where(*conditions).order_by(Record.id),
            )).all(),
        )
        resolver = relations.RecordResolver(session, ctx, principal)
        computed = await resolver.compute_computed(collection, rows)
        for key, operator, value in read_filters:
            rows = [
                row
                for row in rows
                if records_service._match_computed_filter(
                    computed.get(row.id, {}).get(key),
                    operator,
                    value,
                )
            ]
        overall = _python_metric_values(rows, computed, metric_specs)
        group_items = (
            _python_groups(rows, computed, metric_specs, group_by, bucket, bool(computed_group))
            if group_by is not None
            else []
        )
    else:
        columns = [
            _metric_column(session, registry, spec, field).label(f"m_{index}")
            for index, (spec, field) in enumerate(zip(metric_specs, metric_fields, strict=True))
        ]
        overall_row = (await session.execute(select(*columns).where(*conditions))).one()
        overall = {
            spec.token: _normalize_number(overall_row[index])
            for index, spec in enumerate(metric_specs)
        }
        group_items = []
        if group_field is not None:
            group_expression = _sql_expression(session, registry, group_field)
            if bucket is not None:
                group_expression = func.substr(group_expression, 1, DATE_BUCKETS[bucket])
            grouped = (await session.execute(
                select(group_expression.label("group_key"), *columns)
                .where(*conditions)
                .group_by(group_expression)
                .order_by(group_expression),
            )).all()
            for row in grouped:
                group_items.append(
                    {
                        "key": _normalize_number(row[0]),
                        "metrics": {
                            spec.token: _normalize_number(row[index + 1])
                            for index, spec in enumerate(metric_specs)
                        },
                    },
                )
    return {
        "collection": collection.slug,
        "group_by": group_by,
        "bucket": bucket,
        "metrics": overall,
        "groups": group_items,
    }
