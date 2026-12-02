"""Record storage with schema-driven Pydantic validation and portable filtering."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, create_model, model_validator
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import Numeric, Text, cast, func, or_, select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import CrmError, NotFound, RecordValidationError, ValidationError
from ..fields.registry import ModuleRegistry
from ..models import Collection, Record, utcnow
from ..security import Principal
from . import audit

FILTER_OPERATORS = {"eq", "ne", "contains", "gt", "gte", "lt", "lte"}
SYSTEM_SORT_KEYS = {"id", "created_at", "updated_at"}
MAX_LIMIT = 200


def build_record_model(collection: Collection, registry: ModuleRegistry) -> type[BaseModel]:
    """Build a Pydantic model from the collection schema.

    Values are normalized by their field module inside a model validator, so the
    generated model stays declarative while module hooks own the semantics.
    """
    schema_fields = list(collection.fields)

    def _validate_fields(self) -> Any:
        errors: dict[str, str] = {}
        normalized: dict[str, Any] = {}
        for field in schema_fields:
            raw = getattr(self, field.key, None)
            if raw is None or raw == "":
                if field.required:
                    errors[field.key] = "обязательное поле"
                continue
            try:
                normalized[field.key] = registry.validate_value(field.type, raw, field.config or {})
            except CrmError as exc:
                errors[field.key] = exc.message
        if errors:
            raise RecordValidationError(
                "Запись не прошла валидацию",
                details={"fields": errors},
            )
        for key, value in normalized.items():
            setattr(self, key, value)
        return self

    return create_model(
        f"Record_{collection.slug.replace('-', '_')}",
        __config__=ConfigDict(extra="forbid"),
        __validators__={"_validate_fields": model_validator(mode="after")(_validate_fields)},
        **{field.key: (Any, None) for field in schema_fields},
    )


def validate_payload(
    collection: Collection,
    registry: ModuleRegistry,
    payload: Any,
    *,
    partial: bool = False,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError(
            "Тело запроса должно быть JSON-объектом",
            details={"type": type(payload).__name__},
        )
    model = build_record_model(collection, registry)
    known = {field.key for field in collection.fields}
    merged: dict[str, Any] = (
        {key: value for key, value in (existing or {}).items() if key in known}
        if partial
        else {}
    )
    merged.update(payload)
    errors: dict[str, str] = {
        key: "неизвестное поле" for key in sorted(set(merged) - known)
    }
    try:
        instance = model(**{key: value for key, value in merged.items() if key in known})
    except RecordValidationError as exc:
        errors.update(exc.details.get("fields", {}))
        instance = None
    except PydanticValidationError as exc:
        for error in exc.errors(include_url=False):
            errors[".".join(str(part) for part in error["loc"])] = error["msg"]
        instance = None
    if errors or instance is None:
        raise RecordValidationError(
            "Запись не прошла валидацию",
            details={"fields": errors},
        )
    return {key: value for key, value in instance.model_dump().items() if value is not None}


def _is_numeric_field(registry: ModuleRegistry, field_type: str) -> bool:
    module = registry.get(field_type)
    if module is None or module.manifest is None:
        return False
    declared = module.manifest.value_schema.get("type")
    declared_types = [declared] if isinstance(declared, str) else list(declared or [])
    return "number" in declared_types or "integer" in declared_types


def _dialect_name(session: Session) -> str:
    bind = session.get_bind()
    return bind.dialect.name if bind is not None else "sqlite"


def _json_text(session: Session, key: str) -> Any:
    if _dialect_name(session) == "postgresql":
        return func.jsonb_extract_path_text(Record.data, key)
    return func.json_extract(Record.data, f'$."{key}"')


def _json_numeric(session: Session, key: str) -> Any:
    return cast(_json_text(session, key), Numeric)


def _lower_expr(session: Session, expression: Any) -> Any:
    if _dialect_name(session) == "postgresql":
        return func.lower(expression)
    return func.crm_lower(expression)


def _filter_condition(
    session: Session,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    raw_filter: str,
) -> Any:
    parts = raw_filter.split(":", 2)
    if len(parts) != 3:
        raise ValidationError(
            "Формат фильтра: key:op:value",
            details={"filter": raw_filter},
        )
    key, operator, value = parts
    field = fields_by_key.get(key)
    if field is None:
        raise ValidationError(
            f"Неизвестное поле фильтра «{key}»",
            details={"field": key, "available": sorted(fields_by_key)},
        )
    if operator not in FILTER_OPERATORS:
        raise ValidationError(
            f"Неподдерживаемая операция фильтра «{operator}»",
            details={"operator": operator, "available": sorted(FILTER_OPERATORS)},
        )
    numeric = _is_numeric_field(registry, field.type)
    expression = _json_numeric(session, key) if numeric else _json_text(session, key)
    if operator == "contains":
        return _lower_expr(session, _json_text(session, key)).like(f"%{value.lower()}%")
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


def _search_condition(session: Session, query: str) -> Any:
    if _dialect_name(session) == "postgresql":
        document = func.to_tsvector("simple", cast(Record.data, Text))
        return document.op("@@")(func.plainto_tsquery("simple", query))
    return _lower_expr(session, cast(Record.data, Text)).like(f"%{query.lower()}%")


def _order_clauses(
    session: Session,
    registry: ModuleRegistry,
    fields_by_key: dict[str, Any],
    sort: str | None,
) -> list[Any]:
    if not sort:
        return [Record.id.asc()]
    clauses: list[Any] = []
    for raw_part in sort.split(","):
        part = raw_part.strip()
        if not part:
            continue
        descending = part.startswith("-")
        name = part[1:] if part[:1] in {"-", "+"} else part
        if name in SYSTEM_SORT_KEYS:
            column = getattr(Record, name)
        elif name in fields_by_key:
            field = fields_by_key[name]
            column = (
                _json_numeric(session, name)
                if _is_numeric_field(registry, field.type)
                else _json_text(session, name)
            )
        else:
            raise ValidationError(
                f"Неизвестное поле сортировки «{name}»",
                details={"field": name, "available": sorted(SYSTEM_SORT_KEYS | set(fields_by_key))},
            )
        clauses.append(column.desc() if descending else column.asc())
    return clauses or [Record.id.asc()]


def list_records(
    session: Session,
    registry: ModuleRegistry,
    collection: Collection,
    *,
    filters: list[str] | None = None,
    query: str | None = None,
    sort: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Record], int]:
    if limit < 1:
        limit = 1
    limit = min(limit, MAX_LIMIT)
    offset = max(offset, 0)
    fields_by_key = {field.key: field for field in collection.fields}
    statement = select(Record).where(Record.collection_id == collection.id)
    for raw_filter in filters or []:
        statement = statement.where(_filter_condition(session, registry, fields_by_key, raw_filter))
    if query:
        statement = statement.where(_search_condition(session, query))
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.scalars(
        statement.order_by(*_order_clauses(session, registry, fields_by_key, sort))
        .limit(limit)
        .offset(offset),
    ).all()
    return list(rows), int(total)


def get_record(session: Session, collection: Collection, record_id: int) -> Record:
    record = session.get(Record, record_id)
    if record is None or record.collection_id != collection.id:
        raise NotFound(
            f"Запись {record_id} не найдена в «{collection.slug}»",
            details={"collection": collection.slug, "record_id": record_id},
        )
    return record


def serialize_record(record: Record, collection: Collection, registry: ModuleRegistry) -> dict[str, Any]:
    data: dict[str, Any] = {}
    stored = record.data or {}
    for field in collection.fields:
        if field.key not in stored:
            continue
        try:
            data[field.key] = registry.deserialize(field.type, stored[field.key], field.config or {})
        except CrmError:
            data[field.key] = stored[field.key]
    for key, value in stored.items():
        data.setdefault(key, value)
    return {
        "id": record.id,
        "collection": collection.slug,
        "data": data,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def create_record(
    session: Session,
    ctx: AppContext,
    collection: Collection,
    payload: dict[str, Any],
    principal: Principal,
) -> Record:
    try:
        data = validate_payload(collection, ctx.registry, payload)
    except RecordValidationError as exc:
        _audit_failure(ctx, principal, "record.create", collection, exc)
        raise
    record = Record(
        collection_id=collection.id,
        data=data,
        created_by=principal.actor_id,
    )
    session.add(record)
    session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="record.create",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={"fields": sorted(data)},
    )
    session.commit()
    session.refresh(record)
    return record


def update_record(
    session: Session,
    ctx: AppContext,
    collection: Collection,
    record: Record,
    payload: dict[str, Any],
    principal: Principal,
    *,
    partial: bool = True,
) -> Record:
    existing = dict(record.data or {}) if partial else {}
    try:
        data = validate_payload(
            collection,
            ctx.registry,
            payload,
            partial=partial,
            existing=existing,
        )
    except RecordValidationError as exc:
        _audit_failure(ctx, principal, "record.update", collection, exc)
        raise
    record.data = data
    record.updated_at = utcnow()
    audit.record(
        session,
        actor=principal.actor,
        operation="record.update",
        target=f"collection:{collection.slug}:record:{record.id}",
        details={"fields": sorted(payload)},
    )
    session.commit()
    session.refresh(record)
    return record


def delete_record(
    session: Session,
    collection: Collection,
    record: Record,
    principal: Principal,
) -> None:
    record_id = record.id
    session.delete(record)
    audit.record(
        session,
        actor=principal.actor,
        operation="record.delete",
        target=f"collection:{collection.slug}:record:{record_id}",
    )
    session.commit()


def _audit_failure(
    ctx: AppContext,
    principal: Principal,
    operation: str,
    collection: Collection,
    exc: CrmError,
) -> None:
    audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=f"collection:{collection.slug}",
        reason=exc.message,
        details={"code": exc.code, "details": exc.details},
    )
