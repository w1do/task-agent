from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..context import AppContext
from ..errors import (
    CrmError,
    InvalidReference,
    RecordInUse,
    RecordValidationError,
    ValidationError,
)
from ..models import Collection, Field, Record
from ..security import Principal
from . import access

REF_TYPES: frozenset[str] = frozenset({"ref", "ref_many"})
READ_ONLY_TYPES: frozenset[str] = frozenset({"lookup", "rollup"})
RELATION_TYPES: frozenset[str] = REF_TYPES | READ_ONLY_TYPES
ON_DELETE_RULES: tuple[str, ...] = ("restrict", "set_null", "cascade")
ROLLUP_FUNCTIONS: tuple[str, ...] = ("count", "sum", "min", "max", "avg")
MAX_INCLUDE_DEPTH = 3


class ConfigCarrier(Protocol):
    config: dict[str, Any]


def config_text(config: Mapping[str, Any] | None, keys: Sequence[str]) -> str | None:
    for key in keys:
        value = (config or {}).get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def target_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("target", "target_collection"))


def on_delete_of_config(config: Mapping[str, Any] | None) -> str:
    value = config_text(config, ("on_delete",))
    return value if value in ON_DELETE_RULES else "restrict"


def lookup_ref_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("ref", "ref_field", "relation"))


def lookup_source_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("field", "source_field", "lookup_field"))


def rollup_function_of_config(config: Mapping[str, Any] | None) -> str:
    value = config_text(config, ("function",))
    return value if value in ROLLUP_FUNCTIONS else "count"


def rollup_field_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("field", "source_field", "aggregate_field"))


def rollup_ref_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("ref", "ref_field", "relation"))


def rollup_reverse_of_config(config: Mapping[str, Any] | None) -> str | None:
    return config_text(config, ("reverse", "reverse_field", "back_ref"))


def field_target(field: ConfigCarrier) -> str | None:
    return target_of_config(field.config or {})


def field_on_delete(field: ConfigCarrier) -> str:
    return on_delete_of_config(field.config or {})


def _relation_ids(field: Field, value: Any) -> list[int]:
    if field.type == "ref_many":
        if not isinstance(value, list):
            return []
        return [
            item
            for item in value
            if isinstance(item, int) and not isinstance(item, bool)
        ]
    if isinstance(value, int) and not isinstance(value, bool):
        return [value]
    return []


async def validate_references(
    session: AsyncSession,
    collection: Collection,
    values: Mapping[str, Any],
    *,
    exclude_record_id: int | None = None,
) -> None:
    del exclude_record_id
    errors: dict[str, str] = {}
    for field in collection.fields:
        if field.type not in REF_TYPES:
            continue
        if field.key not in values:
            continue
        raw_target = field_target(field)
        if raw_target is None:
            errors[field.key] = "целевая коллекция не задана"
            continue
        target_collection = await session.scalar(
            select(Collection).where(Collection.slug == raw_target),
        )
        if target_collection is None:
            errors[field.key] = f"целевая коллекция «{raw_target}» не найдена"
            continue
        ids = _relation_ids(field, values.get(field.key))
        if not ids:
            continue
        rows = (await session.execute(
            select(Record.id, Record.deleted_at).where(
                Record.collection_id == target_collection.id,
                Record.id.in_(sorted(set(ids))),
            ),
        )).all()
        found: dict[int, Any] = {int(row[0]): row[1] for row in rows}
        for record_id in ids:
            if record_id not in found:
                errors[field.key] = f"запись {record_id} не найдена"
                break
            if found[record_id] is not None:
                errors[field.key] = f"запись {record_id} удалена"
                break
    if errors:
        raise RecordValidationError(
            "Запись не прошла валидацию",
            details={"fields": errors},
        )


@dataclass
class SetNullAction:
    collection: Collection
    record: Record
    field: Field
    target_id: int


@dataclass
class DeletionPlan:
    delete_records: list[tuple[Collection, Record]]
    set_null_actions: list[SetNullAction]


async def _reference_fields(session: AsyncSession) -> list[tuple[Collection, Field]]:
    found: list[tuple[Collection, Field]] = []
    for collection in (await session.scalars(
        select(Collection).order_by(Collection.id).options(selectinload(Collection.fields)),
    )).all():
        for field in collection.fields:
            if field.type in REF_TYPES:
                found.append((collection, field))
    return found


async def _references_to(
    session: AsyncSession,
    reference_fields: list[tuple[Collection, Field]],
    cache: dict[int, list[Record]],
    target_collection: Collection,
    target_id: int,
) -> list[tuple[Collection, Field, Record]]:
    found: list[tuple[Collection, Field, Record]] = []
    for ref_collection, field in reference_fields:
        if field_target(field) != target_collection.slug:
            continue
        records = cache.get(ref_collection.id)
        if records is None:
            records = list(
                (await session.scalars(
                    select(Record).where(
                        Record.collection_id == ref_collection.id,
                        Record.deleted_at.is_(None),
                    ),
                )).all(),
            )
            cache[ref_collection.id] = records
        for ref_record in records:
            if ref_collection.id == target_collection.id and ref_record.id == target_id:
                continue
            value = (ref_record.data or {}).get(field.key)
            if field.type == "ref":
                matched = value == target_id
            else:
                matched = isinstance(value, list) and target_id in value
            if matched:
                found.append((ref_collection, field, ref_record))
    return found


async def plan_deletion(
    session: AsyncSession,
    collection: Collection,
    record: Record,
) -> DeletionPlan:
    reference_fields = await _reference_fields(session)
    cache: dict[int, list[Record]] = {}
    delete_items: list[tuple[Collection, Record]] = [(collection, record)]
    delete_keys: set[tuple[int, int]] = {(collection.id, record.id)}
    queue: list[tuple[Collection, Record]] = [(collection, record)]
    restrict_entries: list[tuple[Collection, Field, Record]] = []
    set_null_raw: list[tuple[Collection, Field, Record, int]] = []
    while queue:
        target_collection, target_record = queue.pop(0)
        for ref_collection, field, ref_record in await _references_to(
            session,
            reference_fields,
            cache,
            target_collection,
            target_record.id,
        ):
            rule = field_on_delete(field)
            if rule == "restrict":
                restrict_entries.append((ref_collection, field, ref_record))
            elif rule == "cascade":
                key = (ref_collection.id, ref_record.id)
                if key not in delete_keys:
                    delete_keys.add(key)
                    delete_items.append((ref_collection, ref_record))
                    queue.append((ref_collection, ref_record))
            else:
                set_null_raw.append(
                    (ref_collection, field, ref_record, target_record.id),
                )

    active_restrict = [
        entry
        for entry in restrict_entries
        if (entry[0].id, entry[2].id) not in delete_keys
    ]
    if active_restrict:
        grouped: dict[tuple[str, str], list[int]] = {}
        for ref_collection, field, ref_record in active_restrict:
            grouped.setdefault((ref_collection.slug, field.key), []).append(ref_record.id)
        references: list[dict[str, Any]] = []
        all_ids: list[int] = []
        for slug, field_key in sorted(grouped):
            ids = sorted(set(grouped[(slug, field_key)]))
            references.append(
                {
                    "collection": slug,
                    "field": field_key,
                    "count": len(ids),
                    "record_ids": ids[:10],
                },
            )
            for record_id in ids:
                if record_id not in all_ids:
                    all_ids.append(record_id)
        all_ids.sort()
        raise RecordInUse(
            f"Запись {record.id} используется в связях: {len(all_ids)} записей",
            details={
                "collection": collection.slug,
                "record_id": record.id,
                "count": len(all_ids),
                "record_ids": all_ids[:10],
                "references": references,
            },
        )

    actions: list[SetNullAction] = []
    seen: set[tuple[int, int, str, int]] = set()
    for ref_collection, field, ref_record, target_id in set_null_raw:
        if (ref_collection.id, ref_record.id) in delete_keys:
            continue
        seen_key = (ref_collection.id, ref_record.id, field.key, target_id)
        if seen_key in seen:
            continue
        seen.add(seen_key)
        actions.append(
            SetNullAction(
                collection=ref_collection,
                record=ref_record,
                field=field,
                target_id=target_id,
            ),
        )
    return DeletionPlan(delete_records=delete_items, set_null_actions=actions)


def _as_number(value: Any) -> float | int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        raw = value.strip().replace(" ", "").replace(",", ".")
        if not raw:
            return None
        try:
            parsed = float(raw)
        except ValueError:
            return None
        return int(parsed) if parsed.is_integer() else parsed
    return None


def _normalize_number(value: float | int) -> float | int:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _aggregate(function: str, values: list[float | int]) -> float | int | None:
    if function == "count":
        return len(values)
    if function == "sum":
        if not values:
            return 0
        return _normalize_number(sum(values))
    if not values:
        return None
    if function == "avg":
        return _normalize_number(sum(values) / len(values))
    if function == "min":
        return _normalize_number(min(values))
    if function == "max":
        return _normalize_number(max(values))
    return None


class RecordResolver:
    def __init__(
        self,
        session: AsyncSession,
        ctx: AppContext,
        principal: Principal | None = None,
    ) -> None:
        self.session = session
        self.ctx = ctx
        self.principal = principal
        self._collections: dict[str, Collection | None] = {}

    async def allowed_keys(self, collection: Collection) -> set[str] | None:
        return await access.allowed_fields(
            self.session,
            self.principal,
            collection,
            write=False,
        )

    async def row_groups(self, collection: Collection) -> list[list[access.RowRule]] | None:
        return await access.row_rule_groups(
            self.session,
            self.principal,
            collection,
            write=False,
        )

    async def get_collection(self, slug: str | None) -> Collection | None:
        if not slug:
            return None
        if slug not in self._collections:
            self._collections[slug] = await self.session.scalar(
                select(Collection)
                .where(Collection.slug == slug)
                .options(selectinload(Collection.fields)),
            )
        return self._collections[slug]

    async def _load_records(
        self,
        collection: Collection,
        ids: set[int],
    ) -> dict[int, Record]:
        if not ids:
            return {}
        rows = (await self.session.scalars(
            select(Record).where(
                Record.collection_id == collection.id,
                Record.id.in_(sorted(ids)),
                Record.deleted_at.is_(None),
            ),
        )).all()
        groups = await self.row_groups(collection)
        if groups is None:
            return {record.id: record for record in rows}
        return {
            record.id: record
            for record in rows
            if access.record_matches_groups(groups, record, self.principal)
        }

    def _deserialize(self, field: Field | None, value: Any) -> Any:
        if field is None:
            return value
        try:
            return self.ctx.registry.deserialize(field.type, value, field.config or {})
        except CrmError:
            return value

    def _source_value(
        self,
        record: Record | None,
        field: Field | None,
        key: str,
    ) -> Any:
        if record is None:
            return None
        raw = (record.data or {}).get(key)
        return self._deserialize(field, raw)

    def _base_data(
        self,
        record: Record,
        collection: Collection,
        computed: Mapping[str, Any],
        allowed: set[str] | None = None,
    ) -> dict[str, Any]:
        stored = record.data or {}
        fields_by_key = {field.key: field for field in collection.fields}
        serialized: dict[str, Any] = {}
        for field in collection.fields:
            if field.type in READ_ONLY_TYPES:
                continue
            if allowed is not None and field.key not in allowed:
                continue
            if field.key in stored:
                serialized[field.key] = self._deserialize(field, stored[field.key])
        for key, value in stored.items():
            if key in serialized:
                continue
            if allowed is not None and key not in allowed:
                continue
            stored_field = fields_by_key.get(key)
            if stored_field is not None and stored_field.type in READ_ONLY_TYPES:
                continue
            serialized.setdefault(key, value)
        for key, value in computed.items():
            if allowed is not None and key not in allowed:
                continue
            serialized[key] = value
        return serialized

    def _serialize_base(
        self,
        record: Record,
        collection: Collection,
        computed: Mapping[str, Any],
        allowed: set[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": record.id,
            "collection": collection.slug,
            "data": self._base_data(record, collection, computed, allowed),
            "schema_version": record.schema_version,
            "created_by": record.created_by,
            "created_at": record.created_at.isoformat() if record.created_at else None,
            "updated_at": record.updated_at.isoformat() if record.updated_at else None,
            "deleted_at": record.deleted_at.isoformat() if record.deleted_at else None,
            "deleted_by": record.deleted_by,
        }

    def _set_all(
        self,
        records: Sequence[Record],
        field: Field,
        value: Any,
        result: dict[int, dict[str, Any]],
    ) -> None:
        for record in records:
            result[record.id][field.key] = value

    async def _compute_lookup(
        self,
        collection: Collection,
        records: Sequence[Record],
        field: Field,
        result: dict[int, dict[str, Any]],
    ) -> None:
        ref_key = lookup_ref_of_config(field.config or {})
        source_key = lookup_source_of_config(field.config or {})
        if not ref_key or not source_key:
            self._set_all(records, field, None, result)
            return
        local_field = next(
            (item for item in collection.fields if item.key == ref_key),
            None,
        )
        if local_field is None or local_field.type not in REF_TYPES:
            self._set_all(records, field, None, result)
            return
        target = await self.get_collection(field_target(local_field))
        if target is None:
            self._set_all(records, field, None, result)
            return
        source_field = next(
            (item for item in target.fields if item.key == source_key),
            None,
        )
        target_allowed = await self.allowed_keys(target)
        if target_allowed is not None and source_key not in target_allowed:
            self._set_all(records, field, None, result)
            return
        ids_by_record = {
            record.id: _relation_ids(local_field, (record.data or {}).get(ref_key))
            for record in records
        }
        targets = await self._load_records(
            target,
            {record_id for ids in ids_by_record.values() for record_id in ids},
        )
        for record in records:
            ids = ids_by_record[record.id]
            if local_field.type == "ref":
                target_id = ids[0] if ids else None
                target_record = targets.get(target_id) if target_id is not None else None
                result[record.id][field.key] = self._source_value(
                    target_record,
                    source_field,
                    source_key,
                )
            else:
                result[record.id][field.key] = [
                    self._source_value(targets[record_id], source_field, source_key)
                    for record_id in ids
                    if record_id in targets
                ]

    async def _compute_rollup(
        self,
        collection: Collection,
        records: Sequence[Record],
        field: Field,
        result: dict[int, dict[str, Any]],
    ) -> None:
        config = field.config or {}
        function = rollup_function_of_config(config)
        source_key = rollup_field_of_config(config)
        ref_key = rollup_ref_of_config(config)
        reverse_key = rollup_reverse_of_config(config)
        related: dict[int, list[Record]] = {record.id: [] for record in records}
        target: Collection | None = None
        source_field: Field | None = None
        local_field = (
            next((item for item in collection.fields if item.key == ref_key), None)
            if ref_key
            else None
        )
        if local_field is not None and local_field.type in REF_TYPES:
            target = await self.get_collection(field_target(local_field))
            if target is None:
                self._set_all(records, field, None, result)
                return
            source_field = (
                next((item for item in target.fields if item.key == source_key), None)
                if source_key
                else None
            )
            target_allowed = await self.allowed_keys(target)
            source_hidden = (
                source_key is not None
                and target_allowed is not None
                and source_key not in target_allowed
            )
            if function != "count" and (source_field is None or source_key is None):
                self._set_all(records, field, None, result)
                return
            if function != "count" and source_hidden:
                self._set_all(records, field, None, result)
                return
            ids_by_record = {
                record.id: _relation_ids(local_field, (record.data or {}).get(ref_key or ""))
                for record in records
            }
            targets = await self._load_records(
                target,
                {record_id for ids in ids_by_record.values() for record_id in ids},
            )
            for record in records:
                related[record.id] = [
                    targets[record_id]
                    for record_id in ids_by_record[record.id]
                    if record_id in targets
                ]
        else:
            effective_reverse = reverse_key or (ref_key if target_of_config(config) else None)
            if effective_reverse is None:
                self._set_all(records, field, None, result)
                return
            target = await self.get_collection(target_of_config(config))
            if target is None:
                self._set_all(records, field, None, result)
                return
            reverse_field = next(
                (item for item in target.fields if item.key == effective_reverse),
                None,
            )
            if reverse_field is None or reverse_field.type not in REF_TYPES:
                self._set_all(records, field, None, result)
                return
            source_field = (
                next((item for item in target.fields if item.key == source_key), None)
                if source_key
                else None
            )
            if function != "count" and (source_field is None or source_key is None):
                self._set_all(records, field, None, result)
                return
            local_ids = {record.id for record in records}
            target_rows = (await self.session.scalars(
                select(Record).where(
                    Record.collection_id == target.id,
                    Record.deleted_at.is_(None),
                ),
            )).all()
            for target_record in target_rows:
                value = (target_record.data or {}).get(effective_reverse)
                if reverse_field.type == "ref":
                    if isinstance(value, int) and not isinstance(value, bool) and value in local_ids:
                        related[value].append(target_record)
                elif isinstance(value, list):
                    for local_id in value:
                        if (
                            isinstance(local_id, int)
                            and not isinstance(local_id, bool)
                            and local_id in local_ids
                        ):
                            related[local_id].append(target_record)
        for record in records:
            related_records = related[record.id]
            if function == "count":
                result[record.id][field.key] = len(related_records)
                continue
            numbers: list[float | int] = []
            for related_record in related_records:
                number = _as_number(
                    self._source_value(related_record, source_field, source_key or ""),
                )
                if number is not None:
                    numbers.append(number)
            result[record.id][field.key] = _aggregate(function, numbers)

    async def compute_computed(
        self,
        collection: Collection,
        records: Sequence[Record],
    ) -> dict[int, dict[str, Any]]:
        result: dict[int, dict[str, Any]] = {record.id: {} for record in records}
        if not records:
            return result
        allowed = await self.allowed_keys(collection)
        for field in collection.fields:
            if allowed is not None and field.key not in allowed:
                continue
            if field.type == "lookup":
                await self._compute_lookup(collection, records, field, result)
            elif field.type == "rollup":
                await self._compute_rollup(collection, records, field, result)
        return result

    async def _add_include(
        self,
        node: dict[str, dict[str, Any]],
        collection: Collection,
        parts: Sequence[str],
        token: str,
    ) -> None:
        key = parts[0]
        field = next((item for item in collection.fields if item.key == key), None)
        if field is None:
            raise ValidationError(
                f"Неизвестное поле раскрытия «{key}»",
                details={
                    "field": key,
                    "collection": collection.slug,
                    "available": sorted(
                        item.key
                        for item in collection.fields
                        if item.type in RELATION_TYPES
                    ),
                },
            )
        if field.type not in RELATION_TYPES:
            raise ValidationError(
                f"Поле «{key}» не является связью",
                details={"field": key, "collection": collection.slug, "include": token},
            )
        child = node.setdefault(key, {})
        if len(parts) == 1:
            return
        if field.type not in REF_TYPES:
            raise ValidationError(
                f"Поле «{key}» не поддерживает вложенное раскрытие",
                details={"field": key, "collection": collection.slug, "include": token},
            )
        target = await self.get_collection(field_target(field))
        if target is None:
            raise InvalidReference(
                f"Целевая коллекция поля «{key}» не найдена",
                details={"field": key, "collection": collection.slug},
            )
        await self._add_include(child, target, parts[1:], token)

    async def parse_include(
        self,
        collection: Collection,
        raw_values: Sequence[str] | None,
    ) -> dict[str, dict[str, Any]] | None:
        if not raw_values:
            return None
        tokens: list[str] = []
        for raw in raw_values:
            for token in raw.split(","):
                cleaned = token.strip()
                if cleaned:
                    tokens.append(cleaned)
        if not tokens:
            return None
        tree: dict[str, dict[str, Any]] = {}
        for token in tokens:
            parts = token.split(".")
            if len(parts) > MAX_INCLUDE_DEPTH:
                raise ValidationError(
                    f"Глубина раскрытия связей больше {MAX_INCLUDE_DEPTH}",
                    details={"include": token, "max_depth": MAX_INCLUDE_DEPTH},
                )
            await self._add_include(tree, collection, parts, token)
        return tree

    async def _build_expansions(
        self,
        collection: Collection,
        records: Sequence[Record],
        tree: dict[str, dict[str, Any]],
        computed: Mapping[int, Mapping[str, Any]],
    ) -> dict[int, dict[str, Any]]:
        result: dict[int, dict[str, Any]] = {record.id: {} for record in records}
        if not tree:
            return result
        fields_by_key = {field.key: field for field in collection.fields}
        allowed_current = await self.allowed_keys(collection)
        for key, child_tree in tree.items():
            if allowed_current is not None and key not in allowed_current:
                continue
            field = fields_by_key.get(key)
            if field is None:
                continue
            if field.type in READ_ONLY_TYPES:
                for record in records:
                    result[record.id][key] = computed.get(record.id, {}).get(key)
                continue
            target = await self.get_collection(field_target(field))
            if target is None:
                for record in records:
                    result[record.id][key] = None if field.type == "ref" else []
                continue
            ids_by_record = {
                record.id: _relation_ids(field, (record.data or {}).get(key))
                for record in records
            }
            targets = await self._load_records(
                target,
                {record_id for ids in ids_by_record.values() for record_id in ids},
            )
            nested = await self.serialize_records(
                target,
                list(targets.values()),
                child_tree if child_tree else None,
            )
            by_id = {item["id"]: item for item in nested}
            for record in records:
                ids = ids_by_record[record.id]
                if field.type == "ref":
                    target_id = ids[0] if ids else None
                    result[record.id][key] = (
                        by_id.get(target_id) if target_id is not None else None
                    )
                else:
                    result[record.id][key] = [
                        by_id[record_id] for record_id in ids if record_id in by_id
                    ]
        return result

    async def serialize_records(
        self,
        collection: Collection,
        records: Sequence[Record],
        tree: dict[str, dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        computed = await self.compute_computed(collection, records)
        allowed = await self.allowed_keys(collection)
        expansions = (
            await self._build_expansions(collection, records, tree, computed)
            if tree is not None
            else None
        )
        items: list[dict[str, Any]] = []
        for record in records:
            item = self._serialize_base(
                record,
                collection,
                computed.get(record.id, {}),
                allowed,
            )
            if expansions is not None:
                item["expanded"] = expansions.get(record.id, {})
            items.append(item)
        return items
