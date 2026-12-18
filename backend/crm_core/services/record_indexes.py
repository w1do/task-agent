from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from sqlalchemy import (
    JSON,
    Column,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    cast,
    func,
    literal_column,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import CreateIndex, DropIndex

from ..fields.registry import ModuleRegistry
from ..models import Record

MAX_INDEX_NAME_LENGTH = 63


class IndexableField(Protocol):
    key: str
    type: str
    config: dict[str, Any]


def is_numeric_field(registry: ModuleRegistry, field_type: str) -> bool:
    module = registry.get(field_type)
    if module is None or module.manifest is None:
        return False
    declared = module.manifest.value_schema.get("type")
    declared_types = [declared] if isinstance(declared, str) else list(declared or [])
    return "number" in declared_types or "integer" in declared_types


def is_date_field(registry: ModuleRegistry, field_type: str) -> bool:
    if field_type.lower() in {"date", "datetime"}:
        return True
    module = registry.get(field_type)
    if module is None or module.manifest is None:
        return False
    return module.manifest.value_schema.get("format") in {"date", "date-time"}


def dialect_name(session: AsyncSession) -> str:
    bind = session.get_bind()
    return bind.dialect.name if bind is not None else "sqlite"


def _literal(value: str) -> Any:
    return literal_column("'" + value.replace("'", "''") + "'")


def _json_column() -> Any:
    return JSON().with_variant(JSONB(), "postgresql")


def _ddl_table() -> Table:
    metadata = MetaData()
    return Table(
        "records",
        metadata,
        Column("id", Integer),
        Column("data", _json_column()),
    )


def json_text_expression(dialect: str, key: str, column: Any = None) -> Any:
    data_column = Record.data if column is None else column
    if dialect == "postgresql":
        return data_column.op("->>")(_literal(key))
    return func.json_extract(data_column, _literal(f'$."{key}"'))


def json_value_expression(
    dialect: str,
    key: str,
    *,
    numeric: bool,
    indexed: bool,
    column: Any = None,
) -> Any:
    expression = json_text_expression(dialect, key, column)
    if not numeric:
        return expression
    if dialect == "sqlite" and indexed:
        return expression
    return cast(expression, Numeric)


def is_indexed(config: Mapping[str, Any] | None) -> bool:
    return bool((config or {}).get("indexed"))


def index_name(collection_id: int, key: str) -> str:
    base = f"ix_records_field_{collection_id}_{key}"
    if len(base) <= MAX_INDEX_NAME_LENGTH:
        return base
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    prefix = f"ix_records_field_{collection_id}_"
    tail = f"_{digest}"
    key_limit = MAX_INDEX_NAME_LENGTH - len(prefix) - len(tail)
    return f"{prefix}{key[:key_limit]}{tail}"


def _desired_indexes(
    collection_id: int,
    fields: Iterable[IndexableField],
    registry: ModuleRegistry,
) -> dict[str, tuple[str, bool]]:
    desired: dict[str, tuple[str, bool]] = {}
    for field in fields:
        if not is_indexed(field.config):
            continue
        numeric = is_numeric_field(registry, field.type)
        desired[index_name(collection_id, field.key)] = (field.key, numeric)
    return desired


async def drop_record_index(session: AsyncSession, name: str) -> None:
    table = _ddl_table()
    await session.execute(DropIndex(Index(name, table.c.id), if_exists=True))


async def create_record_index(
    session: AsyncSession,
    collection_id: int,
    key: str,
    *,
    numeric: bool,
) -> str:
    name = index_name(collection_id, key)
    table = _ddl_table()
    expression = json_value_expression(
        dialect_name(session),
        key,
        numeric=numeric,
        indexed=True,
        column=table.c.data,
    )
    await session.execute(CreateIndex(Index(name, expression)))
    return name


async def sync_collection_indexes(
    session: AsyncSession,
    collection_id: int,
    old_fields: Iterable[IndexableField],
    new_fields: Iterable[IndexableField],
    registry: ModuleRegistry,
) -> list[dict[str, Any]]:
    old_specs = _desired_indexes(collection_id, old_fields, registry)
    new_specs = _desired_indexes(collection_id, new_fields, registry)
    changes: list[dict[str, Any]] = []
    for name, (key, _numeric) in old_specs.items():
        if name in new_specs:
            continue
        await drop_record_index(session, name)
        changes.append({"action": "drop", "field": key, "index": name})
    for name, (key, numeric) in new_specs.items():
        unchanged = name in old_specs and old_specs[name] == (key, numeric)
        if unchanged:
            continue
        action = "recreate" if name in old_specs else "create"
        if name in old_specs:
            await drop_record_index(session, name)
        await create_record_index(session, collection_id, key, numeric=numeric)
        changes.append({"action": action, "field": key, "index": name})
    return changes


async def drop_collection_indexes(
    session: AsyncSession,
    collection_id: int,
    fields: Iterable[IndexableField],
    registry: ModuleRegistry,
) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for name, (key, _numeric) in _desired_indexes(collection_id, fields, registry).items():
        await drop_record_index(session, name)
        changes.append({"action": "drop", "field": key, "index": name})
    return changes
