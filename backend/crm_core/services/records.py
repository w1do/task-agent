from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text, and_, cast, false, func, literal_column, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import (
    ConfirmationRequired,
    CrmError,
    Forbidden,
    NotFound,
    RecordValidationError,
    ValidationError,
)
from ..fields.constraints import (
    ExpressionError,
    evaluate_expression,
    is_empty_value,
    parse_expression,
)
from ..fields.registry import ModuleRegistry
from ..models import Collection, Record, RecordVersion, utcnow
from ..security import Principal
from . import access, audit, pagination, record_indexes, record_versions, relations

FILTER_OPERATORS = {"eq", "ne", "contains", "gt", "gte", "lt", "lte"}
SYSTEM_SORT_KEYS = {"id", "created_at", "updated_at"}
SYSTEM_FILTER_KEYS = SYSTEM_SORT_KEYS
MAX_LIMIT = 200


@dataclass(frozen=True)
class SortKey:
    name: str
    descending: bool
    kind: str
    column: Any


def _parse_filter_parts(raw_filter: str) -> tuple[str, str, str]:
    parts = raw_filter.split(":", 2)
    if len(parts) != 3:
        raise ValidationError(
            "Формат фильтра: key:op:value",
            details={"filter": raw_filter},
        )
    return parts[0], parts[1], parts[2]


def _normalize_filter_value(value: Any, *, numeric: bool) -> Any:
    if not numeric:
        return value
    try:
        parsed: Any = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "Значение фильтра должно быть числом",
            details={"value": value},
        ) from exc
    if parsed.is_integer():
        return int(parsed)
    return parsed


def _comparison_value(value: Any) -> float | int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            parsed = float(value.strip().replace(",", "."))
        except ValueError:
            return None
        return int(parsed) if parsed.is_integer() else parsed
    return None


def _match_computed_filter(value: Any, operator: str, raw_value: str) -> bool:
    if operator == "contains":
        if value is None:
            return False
        if isinstance(value, list):
            return any(raw_value.lower() in str(item).lower() for item in value)
        return raw_value.lower() in str(value).lower()
    if operator in {"eq", "ne"}:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                comparable: Any = _normalize_filter_value(raw_value, numeric=True)
            except ValidationError:
                comparable = raw_value
            matched = bool(value == comparable)
        elif isinstance(value, bool):
            matched = str(value).lower() == raw_value.strip().lower()
        else:
            matched = bool(value == raw_value) if value is not None else False
        return matched if operator == "eq" else not matched
    numeric_value = _comparison_value(value)
    if numeric_value is None:
        return False
    try:
        comparable_number = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "Значение фильтра должно быть числом",
            details={"value": raw_value},
        ) from exc
    if operator == "gt":
        return numeric_value > comparable_number
    if operator == "gte":
        return numeric_value >= comparable_number
    if operator == "lt":
        return numeric_value < comparable_number
    return numeric_value <= comparable_number


def _sort_rows_by_computed(
    rows: list[Record],
    computed: Mapping[int, Mapping[str, Any]],
    key: str,
    descending: bool,
) -> None:
    def sort_key(row: Record) -> tuple[int, float, str]:
        return _computed_sort_key(computed.get(row.id, {}).get(key))

    rows.sort(key=sort_key, reverse=descending)


def _computed_sort_key(value: Any) -> tuple[int, float, str]:
    if value is None:
        return (1, 0.0, "")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (0, float(value), "")
    if isinstance(value, bool):
        return (0, float(int(value)), "")
    return (0, 0.0, str(value))


def _field_computed(field: Any) -> str | None:
    value = (field.config or {}).get("computed")
    return value if isinstance(value, str) and value.strip() else None


def _check_max_length(field: Any, value: Any) -> None:
    config = field.config or {}
    max_length = config.get("max_length")
    if not isinstance(max_length, int) or isinstance(max_length, bool) or max_length < 1:
        return
    if isinstance(value, (str, list, tuple, dict)) and len(value) > max_length:
        raise ValidationError(
            f"значение поля «{field.key}» длиннее {max_length} символов",
            details={
                "field": field.key,
                "max_length": max_length,
                "length": len(value),
            },
        )


def validate_payload(
    collection: Collection,
    registry: ModuleRegistry,
    payload: Any,
    *,
    partial: bool = False,
    existing: dict[str, Any] | None = None,
    creating: bool = False,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError(
            "Тело запроса должно быть JSON-объектом",
            details={"type": type(payload).__name__},
        )
    fields = list(collection.fields)
    fields_by_key = {field.key: field for field in fields}
    read_only_keys = {
        field.key for field in fields if field.type in relations.READ_ONLY_TYPES
    }
    errors: dict[str, str] = {
        key: "неизвестное поле"
        for key in sorted(set(payload) - set(fields_by_key))
    }
    for key in sorted(set(payload) & read_only_keys):
        if not is_empty_value(payload[key]):
            errors[key] = "поле только для чтения"
    merged: dict[str, Any] = (
        {
            key: value
            for key, value in (existing or {}).items()
            if key in fields_by_key and key not in read_only_keys
        }
        if partial
        else {}
    )
    merged.update({
        key: value
        for key, value in payload.items()
        if key in fields_by_key and key not in read_only_keys
    })
    if creating:
        for field in fields:
            if _field_computed(field) is not None:
                continue
            config = field.config or {}
            if "default" in config and (
                field.key not in payload or payload.get(field.key) is None
            ):
                merged[field.key] = copy.deepcopy(config["default"])

    normalized: dict[str, Any] = {}
    computed_fields = [field for field in fields if _field_computed(field) is not None]
    for field in fields:
        if field.key in read_only_keys:
            continue
        if _field_computed(field) is not None:
            continue
        raw = merged.get(field.key)
        if is_empty_value(raw):
            if field.required:
                errors[field.key] = "обязательное поле"
            continue
        try:
            _check_max_length(field, raw)
            converted_value = registry.validate_value(
                field.type,
                raw,
                field.config or {},
            )
        except CrmError as exc:
            errors[field.key] = exc.message
            continue
        if is_empty_value(converted_value):
            if field.required:
                errors[field.key] = "обязательное поле"
            continue
        normalized[field.key] = converted_value

    values: dict[str, Any] = {}
    for field in fields:
        if field.key in read_only_keys:
            continue
        if _field_computed(field) is not None:
            values[field.key] = None
        else:
            values[field.key] = normalized.get(field.key, merged.get(field.key))
    for field in computed_fields:
        config = field.config or {}
        try:
            expression = parse_expression(str(config.get("computed") or ""))
            result = evaluate_expression(expression, values)
        except (ExpressionError, CrmError) as exc:
            errors[field.key] = exc.message if isinstance(exc, CrmError) else str(exc)
            continue
        if is_empty_value(result):
            if field.required:
                errors[field.key] = "обязательное поле"
            values[field.key] = None
            continue
        try:
            _check_max_length(field, result)
            converted = registry.validate_value(field.type, result, config)
        except CrmError as exc:
            errors[field.key] = exc.message
            continue
        if is_empty_value(converted):
            if field.required:
                errors[field.key] = "обязательное поле"
            values[field.key] = None
            continue
        normalized[field.key] = converted
        values[field.key] = converted

    if errors:
        raise RecordValidationError(
            "Запись не прошла валидацию",
            details={"fields": errors},
        )
    return {key: value for key, value in normalized.items() if value is not None}


async def ensure_unique_values(
    session: AsyncSession,
    collection: Collection,
    values: dict[str, Any],
    *,
    exclude_record_id: int | None = None,
) -> None:
    unique_fields = [
        field
        for field in collection.fields
        if bool((field.config or {}).get("unique"))
    ]
    if not unique_fields:
        return
    rows = list(
        (await session.execute(
            select(Record.id, Record.data).where(
                Record.collection_id == collection.id,
                Record.deleted_at.is_(None),
            ),
        )).all(),
    )
    errors: dict[str, str] = {}
    for field in unique_fields:
        if field.key not in values:
            continue
        value = values[field.key]
        if is_empty_value(value):
            continue
        for record_id, record_data in rows:
            if record_id == exclude_record_id:
                continue
            if (record_data or {}).get(field.key) == value:
                errors[field.key] = "значение уже используется"
                break
    if errors:
        raise RecordValidationError(
            "Запись не прошла валидацию",
            details={
                "fields": errors,
                "code": "unique_violation",
                "unique_violation": sorted(errors),
            },
        )


def _is_numeric_field(registry: ModuleRegistry, field_type: str) -> bool:
    return record_indexes.is_numeric_field(registry, field_type)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_datetime_value(value: str, *, key: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(
            f"Значение фильтра для «{key}» должно быть датой ISO 8601",
            details={"field": key, "value": value},
        ) from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def _system_filter_condition(name: str, operator: str, value: str) -> Any:
    if operator == "contains":
        raise ValidationError(
            f"Операция contains не поддерживается для «{name}»",
            details={"field": name, "operator": operator},
        )
    column = getattr(Record, name)
    if name == "id":
        try:
            parsed_number = float(value)
        except ValueError as exc:
            raise ValidationError(
                "Значение фильтра для «id» должно быть числом",
                details={"field": name, "value": value},
            ) from exc
        parsed: Any = int(parsed_number) if parsed_number.is_integer() else parsed_number
    else:
        parsed = _parse_datetime_value(value, key=name)
    if operator == "eq":
        return column == parsed
    if operator == "ne":
        return or_(column != parsed, column.is_(None))
    if operator == "gt":
        return column > parsed
    if operator == "gte":
        return column >= parsed
    if operator == "lt":
        return column < parsed
    return column <= parsed


def _lower_expr(session: AsyncSession, expression: Any) -> Any:
    if record_indexes.dialect_name(session) == "postgresql":
        return func.lower(expression)
    return func.crm_lower(expression)


def _filter_condition(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    raw_filter: str,
) -> Any:
    key, operator, value = _parse_filter_parts(raw_filter)
    available = sorted(SYSTEM_FILTER_KEYS | set(fields_by_key))
    if operator not in FILTER_OPERATORS:
        raise ValidationError(
            f"Неподдерживаемая операция фильтра «{operator}»",
            details={"operator": operator, "available": sorted(FILTER_OPERATORS)},
        )
    if key in SYSTEM_FILTER_KEYS:
        return _system_filter_condition(key, operator, value)
    field = fields_by_key.get(key)
    if field is None:
        raise ValidationError(
            f"Неизвестное поле фильтра «{key}»",
            details={"field": key, "available": available},
        )
    numeric = _is_numeric_field(registry, field.type)
    indexed = record_indexes.is_indexed(field.config)
    dialect = record_indexes.dialect_name(session)
    expression = record_indexes.json_value_expression(
        dialect,
        key,
        numeric=numeric,
        indexed=indexed,
    )
    if operator == "contains":
        text_expression = record_indexes.json_text_expression(dialect, key)
        pattern = f"%{_escape_like(value.lower())}%"
        return _lower_expr(session, text_expression).like(pattern, escape="\\")
    if numeric:
        try:
            parsed: Any = float(value)
        except ValueError as exc:
            raise ValidationError(
                f"Значение фильтра для «{key}» должно быть числом",
                details={"field": key, "value": value},
            ) from exc
        if parsed.is_integer():
            parsed = int(parsed)
    else:
        parsed = value
    if operator == "eq":
        return expression == parsed
    if operator == "ne":
        return or_(expression != parsed, expression.is_(None))
    if operator == "gt":
        return expression > parsed
    if operator == "gte":
        return expression >= parsed
    if operator == "lt":
        return expression < parsed
    return expression <= parsed


def _row_rule_condition(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    rule: access.RowRule,
    principal: Principal | None,
) -> Any:
    if rule.field in access.OWNER_FIELDS:
        self_value = access.is_self_rule_value(rule.value)
        if self_value:
            candidates: set[str] = set()
            if principal is not None:
                candidates.add(principal.actor_id)
                if principal.email:
                    candidates.add(principal.email)
                if principal.user_id is not None:
                    candidates.add(str(principal.user_id))
            condition: Any = Record.created_by.in_(sorted(candidates)) if candidates else false()
            if rule.op == "ne":
                return or_(
                    Record.created_by.is_(None),
                    Record.created_by.notin_(sorted(candidates)) if candidates else true(),
                )
            return condition
        else:
            expected = access.substitute_rule_value(rule.value, principal)
            condition = Record.created_by == expected
        if rule.op == "ne":
            return or_(Record.created_by != expected, Record.created_by.is_(None))
        return condition
    if rule.field not in fields_by_key:
        return false()
    substituted = access.substitute_rule_value(rule.value, principal)
    return _filter_condition(
        session,
        registry,
        fields_by_key,
        f"{rule.field}:{rule.op}:{substituted}",
    )


def _row_groups_condition(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    groups: list[list[access.RowRule]],
    principal: Principal | None,
) -> Any:
    if not groups:
        return false()
    return or_(
        *[
            and_(
                *[
                    _row_rule_condition(session, registry, fields_by_key, rule, principal)
                    for rule in group
                ],
            )
            for group in groups
        ],
    )


def _check_hidden_filter_keys(
    filters: list[str] | None,
    sort: str | None,
    fields_by_key: dict[str, Any],
    allowed_fields: set[str] | None,
) -> None:
    if allowed_fields is None:
        return
    for raw_filter in filters or []:
        key = raw_filter.split(":", 1)[0]
        if key in fields_by_key and key not in allowed_fields:
            raise ValidationError(
                f"Поле «{key}» скрыто правами доступа",
                details={"field": key, "code": "field_forbidden"},
            )
    if sort:
        for raw_part in sort.split(","):
            part = raw_part.strip()
            if not part:
                continue
            name = part[1:] if part[:1] in {"-", "+"} else part
            if name in fields_by_key and name not in allowed_fields:
                raise ValidationError(
                    f"Поле «{name}» скрыто правами доступа",
                    details={"field": name, "code": "field_forbidden"},
                )


def _filter_visible(data: Mapping[str, Any] | None, allowed: set[str] | None) -> dict[str, Any]:
    if allowed is None:
        return dict(data or {})
    return {key: value for key, value in (data or {}).items() if key in allowed}


def _ensure_write_fields(
    payload: Mapping[str, Any],
    collection: Collection,
    allowed_write: set[str] | None,
) -> None:
    if allowed_write is None:
        return
    schema_keys = {field.key for field in collection.fields}
    forbidden = sorted(key for key in payload if key in schema_keys and key not in allowed_write)
    if forbidden:
        raise Forbidden(
            "Нет права на запись полей",
            details={"fields": forbidden, "collection": collection.slug},
        )


async def _ensure_record_row_access(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    record: Record,
    *,
    operation: str,
) -> None:
    groups = await access.row_rule_groups(session, principal, collection, write=True)
    if groups is None:
        return
    if access.record_matches_groups(groups, record, principal):
        return
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason="Запись вне области доступа",
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(
        "Запись вне области доступа",
        details={"collection": collection.slug, "record_id": record.id},
    )


def validate_filter_expression(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    raw_filter: str,
) -> Any:
    return _filter_condition(session, registry, fields_by_key, raw_filter)


def validate_sort_expression(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    sort: str | None,
) -> list[SortKey]:
    return _order_specs(session, registry, fields_by_key, sort)


def _search_config_allowed(config: str) -> str:
    return config if config in {"russian", "simple"} else "russian"


def _search_condition(session: AsyncSession, query: str, search_config: str = "russian") -> Any:
    if record_indexes.dialect_name(session) == "postgresql":
        config = _search_config_allowed(search_config)
        config_expression: Any = literal_column(f"'{config}'::regconfig")
        document: Any = literal_column("search_tsv")
        return document.op("@@")(func.websearch_to_tsquery(config_expression, query))
    pattern = f"%{_escape_like(query.lower())}%"
    return _lower_expr(session, cast(Record.data, Text)).like(pattern, escape="\\")


def _order_specs(
    session: AsyncSession,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    sort: str | None,
) -> list[SortKey]:
    specs: list[SortKey] = []
    dialect = record_indexes.dialect_name(session)
    if not sort:
        specs.append(SortKey("id", False, "id", Record.id))
        return specs
    for raw_part in sort.split(","):
        part = raw_part.strip()
        if not part:
            continue
        descending = part.startswith("-")
        name = part[1:] if part[:1] in {"-", "+"} else part
        if name in SYSTEM_SORT_KEYS:
            column = getattr(Record, name)
            kind = "id" if name == "id" else "datetime"
        elif name in fields_by_key:
            field = fields_by_key[name]
            numeric = _is_numeric_field(registry, field.type)
            column = record_indexes.json_value_expression(
                dialect,
                name,
                numeric=numeric,
                indexed=record_indexes.is_indexed(field.config),
            )
            kind = "numeric" if numeric else "text"
        else:
            raise ValidationError(
                f"Неизвестное поле сортировки «{name}»",
                details={"field": name, "available": sorted(SYSTEM_SORT_KEYS | set(fields_by_key))},
            )
        specs.append(SortKey(name, descending, kind, column))
    if not specs:
        specs.append(SortKey("id", False, "id", Record.id))
    if not any(spec.name == "id" for spec in specs):
        specs.append(SortKey("id", False, "id", Record.id))
    return specs


def _order_clauses(specs: list[SortKey]) -> list[Any]:
    return [
        spec.column.desc().nulls_last() if spec.descending else spec.column.asc().nulls_last()
        for spec in specs
    ]


def _sort_signature(specs: list[SortKey]) -> str:
    return ";".join(
        f"{spec.name}:{'desc' if spec.descending else 'asc'}:{spec.kind}" for spec in specs
    )


def _cursor_value(row: Record, spec: SortKey) -> Any:
    if spec.kind == "id":
        return int(row.id)
    if spec.kind == "datetime":
        value = getattr(row, spec.name)
        return value.isoformat() if isinstance(value, datetime) else None
    value = (row.data or {}).get(spec.name)
    if value is None or isinstance(value, (int, float, str, bool)):
        return value
    return str(value)


def _invalid_cursor(reason: str) -> ValidationError:
    return ValidationError(
        "Невалидный курсор",
        details={"code": "invalid_cursor", "reason": reason},
    )


def _coerce_cursor_value(spec: SortKey, value: Any) -> Any:
    if value is None:
        if spec.kind == "id":
            raise _invalid_cursor("keys")
        return None
    if spec.kind == "id":
        if isinstance(value, bool) or not isinstance(value, int):
            raise _invalid_cursor("keys")
        return value
    if spec.kind == "datetime":
        if not isinstance(value, str):
            raise _invalid_cursor("keys")
        try:
            return _parse_datetime_value(value, key=spec.name)
        except ValidationError as exc:
            raise _invalid_cursor("keys") from exc
    if spec.kind == "numeric":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _invalid_cursor("keys")
        return value
    if not isinstance(value, (str, int, float, bool)):
        raise _invalid_cursor("keys")
    return value


def _cursor_condition(specs: list[SortKey], raw_values: list[Any]) -> Any:
    values = [
        _coerce_cursor_value(spec, value)
        for spec, value in zip(specs, raw_values, strict=True)
    ]
    conditions: list[Any] = []
    prefix: list[Any] = []
    for spec, value in zip(specs, values, strict=True):
        column = spec.column
        comparison: Any
        if value is None:
            comparison = false()
        elif spec.descending:
            comparison = or_(column < value, column.is_(None))
        else:
            comparison = or_(column > value, column.is_(None))
        conditions.append(and_(*prefix, comparison))
        equality = column.is_(None) if value is None else column == value
        prefix.append(equality)
    return or_(*conditions)


async def list_records(
    session: AsyncSession,
    registry: ModuleRegistry,
    collection: Collection,
    *,
    filters: list[str] | None = None,
    query: str | None = None,
    sort: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    offset: int = 0,
    trash: bool = False,
    ctx: AppContext | None = None,
    principal: Principal | None = None,
    extra_conditions: list[Any] | None = None,
) -> tuple[list[Record], int, str | None]:
    if limit < 1:
        limit = 1
    limit = min(limit, MAX_LIMIT)
    offset = max(offset, 0)
    fields_by_key = {field.key: field for field in collection.fields}
    deleted_condition = (
        Record.deleted_at.is_not(None) if trash else Record.deleted_at.is_(None)
    )
    statement = select(Record).where(
        Record.collection_id == collection.id,
        deleted_condition,
    )
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    _check_hidden_filter_keys(filters, sort, fields_by_key, allowed_read)
    row_groups = await access.row_rule_groups(session, principal, collection, write=False)
    if row_groups is not None:
        statement = statement.where(
            _row_groups_condition(
                session,
                registry,
                fields_by_key,
                row_groups,
                principal,
            ),
        )
    if extra_conditions:
        statement = statement.where(*extra_conditions)
    read_filters: list[tuple[str, str, str]] = []
    for raw_filter in filters or []:
        key, operator, value = _parse_filter_parts(raw_filter)
        field = fields_by_key.get(key)
        if field is not None and field.type in relations.READ_ONLY_TYPES:
            if operator not in FILTER_OPERATORS:
                raise ValidationError(
                    f"Неподдерживаемая операция фильтра «{operator}»",
                    details={"operator": operator, "available": sorted(FILTER_OPERATORS)},
                )
            read_filters.append((key, operator, value))
            continue
        statement = statement.where(_filter_condition(session, registry, fields_by_key, raw_filter))
    if query:
        search_config = ctx.settings.search_config if ctx is not None else "russian"
        statement = statement.where(_search_condition(session, query, search_config))

    read_sorts: list[tuple[str, bool]] = []
    sql_sort_tokens: list[str] = []
    if sort:
        for raw_part in sort.split(","):
            part = raw_part.strip()
            if not part:
                continue
            descending = part.startswith("-")
            name = part[1:] if part[:1] in {"-", "+"} else part
            field = fields_by_key.get(name)
            if field is not None and field.type in relations.READ_ONLY_TYPES:
                read_sorts.append((name, descending))
            else:
                sql_sort_tokens.append(part)
    sql_sort = ",".join(sql_sort_tokens) if sql_sort_tokens else None
    order_specs = _order_specs(session, registry, fields_by_key, sql_sort)
    order_clauses = _order_clauses(order_specs)
    sort_signature = _sort_signature(order_specs)

    cursor_condition: Any = None
    if cursor is not None:
        if read_filters or read_sorts:
            raise _invalid_cursor("computed")
        if ctx is None:
            raise ValidationError(
                "Курсорная пагинация требует контекст приложения",
                details={"code": "invalid_cursor"},
            )
        secret = ctx.settings.secret_key.get_secret_value()
        raw_values = pagination.decode_cursor(
            secret,
            cursor,
            collection_id=collection.id,
            sort=sort_signature,
            trash=trash,
            key_count=len(order_specs),
        )
        cursor_condition = _cursor_condition(order_specs, raw_values)

    if read_filters or read_sorts:
        if ctx is None:
            raise ValidationError(
                "Фильтрация и сортировка по вычисляемым связям требует контекст приложения",
                details={
                    "fields": sorted(
                        {item[0] for item in read_filters} | {item[0] for item in read_sorts},
                    ),
                },
            )
        all_rows = list(
            (await session.scalars(statement.order_by(*order_clauses))).all(),
        )
        resolver = relations.RecordResolver(session, ctx, principal)
        computed = await resolver.compute_computed(collection, all_rows)
        rows = all_rows
        for key, operator, value in read_filters:
            rows = [
                row
                for row in rows
                if _match_computed_filter(computed.get(row.id, {}).get(key), operator, value)
            ]
        for key, descending in reversed(read_sorts):
            _sort_rows_by_computed(rows, computed, key, descending)
        total = len(rows)
        return rows[offset : offset + limit], int(total), None

    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    paged_statement = statement
    effective_offset = 0
    if cursor_condition is not None:
        paged_statement = paged_statement.where(cursor_condition)
    else:
        effective_offset = offset
    fetched = list(
        (await session.scalars(
            paged_statement.order_by(*order_clauses)
            .limit(limit + 1)
            .offset(effective_offset),
        )).all(),
    )
    has_more = len(fetched) > limit
    page = fetched[:limit]
    next_cursor: str | None = None
    if has_more and page and ctx is not None:
        secret = ctx.settings.secret_key.get_secret_value()
        next_cursor = pagination.encode_cursor(
            secret,
            pagination.CursorState(
                collection_id=collection.id,
                sort=sort_signature,
                trash=trash,
                values=[_cursor_value(page[-1], spec) for spec in order_specs],
            ),
        )
    return page, int(total), next_cursor


async def get_record(
    session: AsyncSession,
    collection: Collection,
    record_id: int,
    *,
    include_deleted: bool = False,
) -> Record:
    record = await session.get(Record, record_id)
    if (
        record is None
        or record.collection_id != collection.id
        or (not include_deleted and record.deleted_at is not None)
    ):
        raise NotFound(
            f"Запись {record_id} не найдена в «{collection.slug}»",
            details={"collection": collection.slug, "record_id": record_id},
        )
    return record


def serialize_record(record: Record, collection: Collection, registry: ModuleRegistry) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    stored = record.data or {}
    for field in collection.fields:
        if field.key not in stored:
            continue
        try:
            serialized[field.key] = registry.deserialize(field.type, stored[field.key], field.config or {})
        except CrmError:
            serialized[field.key] = stored[field.key]
    for key, value in stored.items():
        serialized.setdefault(key, value)
    return {
        "id": record.id,
        "collection": collection.slug,
        "data": serialized,
        "schema_version": record.schema_version,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


async def create_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    payload: dict[str, Any],
    principal: Principal,
) -> Record:
    allowed_write = await access.allowed_fields(session, principal, collection, write=True)
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    _ensure_write_fields(payload, collection, allowed_write)
    try:
        values = validate_payload(
            collection,
            ctx.registry,
            payload,
            creating=True,
        )
        await relations.validate_references(session, collection, values)
        await ensure_unique_values(session, collection, values)
    except RecordValidationError as exc:
        await _audit_failure(ctx, principal, "record.create", collection, exc)
        raise
    probe = Record(
        collection_id=collection.id,
        data=values,
        created_by=principal.actor_id,
    )
    await _ensure_record_row_access(
        session,
        ctx,
        principal,
        collection,
        probe,
        operation="record.create",
    )
    record = Record(
        collection_id=collection.id,
        data=values,
        schema_version=collection.schema_version,
        created_by=principal.actor_id,
    )
    session.add(record)
    await session.flush()
    await record_versions.append_version(
        session,
        record=record,
        operation="create",
        data_before=None,
        data_after=copy.deepcopy(values),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.create",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(_filter_visible(values, allowed_read)),
            **audit.record_diff(
                {},
                _filter_visible(values, allowed_read),
            ),
        },
    )
    await session.commit()
    await session.refresh(record)
    return record


async def update_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record: Record,
    payload: dict[str, Any],
    principal: Principal,
    *,
    partial: bool = True,
) -> Record:
    before = copy.deepcopy(dict(record.data or {}))
    allowed_write = await access.allowed_fields(session, principal, collection, write=True)
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    _ensure_write_fields(payload, collection, allowed_write)
    await _ensure_record_row_access(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.update",
    )
    hidden_existing = (
        {
            key: value
            for key, value in before.items()
            if key not in allowed_write
        }
        if allowed_write is not None
        else {}
    )
    existing = dict(record.data or {}) if partial else {}
    try:
        values = validate_payload(
            collection,
            ctx.registry,
            payload,
            partial=partial,
            existing=existing,
        )
        await relations.validate_references(session, collection, values)
        await ensure_unique_values(
            session,
            collection,
            values,
            exclude_record_id=record.id,
        )
    except RecordValidationError as exc:
        await _audit_failure(ctx, principal, "record.update", collection, exc)
        raise
    if hidden_existing:
        values.update(hidden_existing)
    record.data = values
    record.schema_version = collection.schema_version
    record.updated_at = utcnow()
    await _ensure_record_row_access(
        session,
        ctx,
        principal,
        collection,
        record,
        operation="record.update",
    )
    await record_versions.append_version(
        session,
        record=record,
        operation="update",
        data_before=before,
        data_after=copy.deepcopy(values),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.update",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(_filter_visible(payload, allowed_read)),
            **audit.record_diff(
                _filter_visible(before, allowed_read),
                _filter_visible(values, allowed_read),
            ),
        },
    )
    await session.commit()
    await session.refresh(record)
    return record


async def delete_record(
    session: AsyncSession,
    collection: Collection,
    record: Record,
    principal: Principal,
) -> None:
    plan = await relations.plan_deletion(session, collection, record)
    now = utcnow()
    root_key = (collection.id, record.id)
    for ref_collection, ref_record in plan.delete_records:
        before = copy.deepcopy(dict(ref_record.data or {}))
        allowed_read = await access.allowed_fields(
            session,
            principal,
            ref_collection,
            write=False,
        )
        visible_before = _filter_visible(before, allowed_read)
        ref_record.deleted_at = now
        ref_record.deleted_by = principal.actor_id
        ref_record.updated_at = now
        await record_versions.append_version(
            session,
            record=ref_record,
            operation="delete",
            data_before=copy.deepcopy(before),
            data_after=copy.deepcopy(before),
            actor=principal.actor,
        )
        details: dict[str, Any] = {
            "fields": sorted(visible_before),
            **audit.record_diff(visible_before, {}),
        }
        if (ref_collection.id, ref_record.id) != root_key:
            details["cascade_from"] = {
                "collection": collection.slug,
                "record_id": record.id,
            }
        audit.record(
            session,
            actor=principal.actor,
            operation="record.delete",
            target=f"collection:{ref_collection.slug}:record:{ref_record.id}",
            details=details,
        )
    changes: dict[tuple[int, int], tuple[Collection, Record, list[relations.SetNullAction]]] = {}
    for action in plan.set_null_actions:
        key = (action.collection.id, action.record.id)
        if key not in changes:
            changes[key] = (action.collection, action.record, [])
        changes[key][2].append(action)
    for ref_collection, ref_record, actions in changes.values():
        before = copy.deepcopy(dict(ref_record.data or {}))
        allowed_read = await access.allowed_fields(
            session,
            principal,
            ref_collection,
            write=False,
        )
        data = dict(ref_record.data or {})
        for action in actions:
            if action.field.type == "ref":
                if data.get(action.field.key) == action.target_id:
                    data.pop(action.field.key, None)
            else:
                raw_value = data.get(action.field.key)
                if isinstance(raw_value, list):
                    remaining = [
                        item for item in raw_value if item != action.target_id
                    ]
                    if remaining:
                        data[action.field.key] = remaining
                    else:
                        data.pop(action.field.key, None)
        after = copy.deepcopy(data)
        ref_record.data = after
        ref_record.updated_at = now
        await record_versions.append_version(
            session,
            record=ref_record,
            operation="update",
            data_before=before,
            data_after=copy.deepcopy(after),
            actor=principal.actor,
        )
        audit.record(
            session,
            actor=principal.actor,
            operation="record.update",
            target=f"collection:{ref_collection.slug}:record:{ref_record.id}",
            details={
                "fields": sorted(
                    set(_filter_visible(before, allowed_read))
                    | set(_filter_visible(after, allowed_read)),
                ),
                **audit.record_diff(
                    _filter_visible(before, allowed_read),
                    _filter_visible(after, allowed_read),
                ),
                "reason": "on_delete:set_null",
            },
        )
    await session.commit()


async def serialize_records(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    records: list[Record],
    *,
    include: list[str] | None = None,
    principal: Principal | None = None,
) -> list[dict[str, Any]]:
    resolver = relations.RecordResolver(session, ctx, principal)
    tree = await resolver.parse_include(collection, include)
    return await resolver.serialize_records(collection, records, tree)


async def restore_record(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_id: int,
    principal: Principal,
) -> Record:
    record = await session.get(Record, record_id)
    if (
        record is None
        or record.collection_id != collection.id
        or record.deleted_at is None
    ):
        raise NotFound(
            f"Запись {record_id} не найдена в корзине «{collection.slug}»",
            details={
                "collection": collection.slug,
                "record_id": record_id,
                "trash": True,
            },
        )
    before = copy.deepcopy(dict(record.data or {}))
    try:
        await relations.validate_references(session, collection, before)
        await ensure_unique_values(
            session,
            collection,
            before,
            exclude_record_id=record.id,
        )
    except RecordValidationError as exc:
        await _audit_failure(ctx, principal, "record.restore", collection, exc)
        raise
    record.deleted_at = None
    record.deleted_by = None
    record.updated_at = utcnow()
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    visible_before = _filter_visible(before, allowed_read)
    await record_versions.append_version(
        session,
        record=record,
        operation="restore",
        data_before=copy.deepcopy(before),
        data_after=copy.deepcopy(before),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.restore",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(visible_before),
            **audit.record_diff({}, visible_before),
        },
    )
    await session.commit()
    await session.refresh(record)
    return record


async def purge_record(
    session: AsyncSession,
    collection: Collection,
    record_id: int,
    principal: Principal,
    *,
    confirm: bool = False,
) -> None:
    if not confirm:
        raise ConfirmationRequired(
            "Для окончательного удаления записи требуется confirm=true",
            details={"collection": collection.slug, "record_id": record_id},
        )
    record = await session.get(Record, record_id)
    if record is None or record.collection_id != collection.id:
        raise NotFound(
            f"Запись {record_id} не найдена в «{collection.slug}»",
            details={"collection": collection.slug, "record_id": record_id},
        )
    if record.deleted_at is None:
        raise ValidationError(
            "Окончательно удалить можно только запись из корзины",
            details={
                "collection": collection.slug,
                "record_id": record_id,
                "code": "not_in_trash",
            },
        )
    before = copy.deepcopy(dict(record.data or {}))
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    visible_before = _filter_visible(before, allowed_read)
    await session.delete(record)
    audit.record(
        session,
        actor=principal.actor,
        operation="record.purge",
        target=f"collection:{collection.slug}:record:{record_id}",
        details={
            "fields": sorted(visible_before),
            **audit.record_diff(visible_before, {}),
        },
    )
    await session.commit()


async def list_record_versions(
    session: AsyncSession,
    collection: Collection,
    record_id: int,
) -> tuple[Record, list[RecordVersion]]:
    record = await session.get(Record, record_id)
    if record is None or record.collection_id != collection.id:
        raise NotFound(
            f"Запись {record_id} не найдена в «{collection.slug}»",
            details={"collection": collection.slug, "record_id": record_id},
        )
    return record, await record_versions.list_versions(session, record)


async def rollback_record_version(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    record_id: int,
    version: int,
    principal: Principal,
    *,
    confirm: bool = False,
) -> Record:
    if not confirm:
        raise ConfirmationRequired(
            "Для отката записи к версии требуется confirm=true",
            details={"collection": collection.slug, "record_id": record_id, "version": version},
        )
    record = await get_record(session, collection, record_id)
    version_row = await record_versions.get_version(session, record, version)
    target = version_row.data_after
    if not isinstance(target, dict):
        raise ValidationError(
            "Версия не содержит данных записи",
            details={"record_id": record_id, "version": version},
        )
    before = copy.deepcopy(dict(record.data or {}))
    try:
        values = validate_payload(
            collection,
            ctx.registry,
            target,
            partial=False,
        )
        await relations.validate_references(session, collection, values)
        await ensure_unique_values(
            session,
            collection,
            values,
            exclude_record_id=record.id,
        )
    except RecordValidationError as exc:
        await _audit_failure(ctx, principal, "record.rollback", collection, exc)
        raise
    record.data = values
    record.schema_version = collection.schema_version
    record.updated_at = utcnow()
    allowed_read = await access.allowed_fields(session, principal, collection, write=False)
    await record_versions.append_version(
        session,
        record=record,
        operation="rollback",
        data_before=before,
        data_after=copy.deepcopy(values),
        actor=principal.actor,
    )
    audit.record(
        session,
        actor=principal.actor,
        operation="record.rollback",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={
            "fields": sorted(_filter_visible(values, allowed_read)),
            **audit.record_diff(
                _filter_visible(before, allowed_read),
                _filter_visible(values, allowed_read),
            ),
            "version": version,
        },
    )
    await session.commit()
    await session.refresh(record)
    return record


async def migrate_collection_records(
    session: AsyncSession,
    collection: Collection,
) -> int:
    result = await session.execute(
        update(Record)
        .where(
            Record.collection_id == collection.id,
            Record.schema_version != collection.schema_version,
        )
        .values(
            schema_version=collection.schema_version,
            updated_at=utcnow(),
        ),
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def migrate_records(
    session: AsyncSession,
    collection_slug: str | None = None,
) -> dict[str, Any]:
    if collection_slug is not None:
        collection = await session.scalar(
            select(Collection).where(Collection.slug == collection_slug),
        )
        if collection is None:
            raise NotFound(
                f"Коллекция «{collection_slug}» не найдена",
                details={"collection": collection_slug},
            )
        collections = [collection]
    else:
        collections = list(
            (await session.scalars(select(Collection).order_by(Collection.id))).all(),
        )
    items: list[dict[str, Any]] = []
    for collection in collections:
        migrated = await migrate_collection_records(session, collection)
        items.append(
            {
                "slug": collection.slug,
                "schema_version": collection.schema_version,
                "migrated": migrated,
            },
        )
    await session.commit()
    return {
        "collections": items,
        "migrated": sum(item["migrated"] for item in items),
    }


async def _audit_failure(
    ctx: AppContext,
    principal: Principal,
    operation: str,
    collection: Collection,
    exc: CrmError,
) -> None:
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason=exc.message,
        details={"code": exc.code, "details": exc.details},
    )
