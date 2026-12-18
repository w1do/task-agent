from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..context import AppContext
from ..errors import CrmError, InvalidReference, NameConflict, NotFound, ValidationError
from ..fields.constraints import (
    ExpressionError,
    expression_fields,
    is_empty_value,
    module_config,
    parse_expression,
)
from ..fields.jsonschema import validate_json_schema
from ..models import (
    Collection,
    CollectionPermission,
    DataSnapshot,
    Draft,
    MenuItem,
    Record,
    User,
)
from . import relations

SLUG_PATTERN = r"^[a-z][a-z0-9-]*$"
KEY_PATTERN = r"^[a-z][a-z0-9_]*$"


class OperationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class CollectionRef(OperationModel):
    slug: str | None = Field(default=None, pattern=SLUG_PATTERN, max_length=80)
    collection: str | None = Field(default=None, pattern=SLUG_PATTERN, max_length=80)

    @model_validator(mode="after")
    def _resolve_slug(self) -> CollectionRef:
        target = self.slug or self.collection
        if not target:
            raise ValueError("требуется slug коллекции")
        if self.slug and self.collection and self.slug != self.collection:
            raise ValueError("slug и collection не совпадают")
        self.slug = target
        return self


class FieldSpec(OperationModel):
    key: str = Field(pattern=KEY_PATTERN, max_length=64)
    label: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=80)
    required: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    order: int | None = None


class CreateCollectionOp(OperationModel):
    op: Literal["create_collection"]
    slug: str = Field(pattern=SLUG_PATTERN, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=80)
    view: dict[str, Any] = Field(default_factory=dict)
    fields: list[FieldSpec] = Field(default_factory=list)


class UpdateCollectionOp(CollectionRef):
    op: Literal["update_collection"]
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=80)


class DeleteCollectionOp(CollectionRef):
    op: Literal["delete_collection"]


class RenameCollectionOp(CollectionRef):
    op: Literal["rename_collection"]
    new_slug: str = Field(pattern=SLUG_PATTERN, max_length=80)


class AddFieldOp(CollectionRef):
    op: Literal["add_field"]
    key: str = Field(pattern=KEY_PATTERN, max_length=64)
    label: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=80)
    required: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    order: int | None = None


class UpdateFieldOp(CollectionRef):
    op: Literal["update_field"]
    key: str = Field(pattern=KEY_PATTERN, max_length=64)
    new_key: str | None = Field(default=None, pattern=KEY_PATTERN, max_length=64)
    label: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = Field(default=None, min_length=1, max_length=80)
    required: bool | None = None
    config: dict[str, Any] | None = None
    order: int | None = None


class RenameFieldOp(CollectionRef):
    op: Literal["rename_field"]
    key: str = Field(pattern=KEY_PATTERN, max_length=64)
    new_key: str = Field(pattern=KEY_PATTERN, max_length=64)


class RemoveFieldOp(CollectionRef):
    op: Literal["remove_field"]
    key: str = Field(pattern=KEY_PATTERN, max_length=64)


class SetViewOp(CollectionRef):
    op: Literal["set_view"]
    view: dict[str, Any]


class UpsertMenuItemOp(OperationModel):
    op: Literal["upsert_menu_item"]
    id: int | None = None
    label: str = Field(min_length=1, max_length=200)
    icon: str | None = Field(default=None, max_length=80)
    order: int | None = None
    parent: str | None = Field(default=None, max_length=200)
    parent_id: int | None = None
    collection: str | None = Field(default=None, pattern=SLUG_PATTERN, max_length=80)


class DeleteMenuItemOp(OperationModel):
    op: Literal["delete_menu_item"]
    id: int | None = None
    label: str | None = Field(default=None, max_length=200)


class SetPermissionOp(CollectionRef):
    op: Literal["set_permission"]
    user_email: str = Field(min_length=3, max_length=320)
    can_read: bool = True
    can_write: bool = False


OP_MODELS: dict[str, type[OperationModel]] = {
    "create_collection": CreateCollectionOp,
    "update_collection": UpdateCollectionOp,
    "rename_collection": RenameCollectionOp,
    "delete_collection": DeleteCollectionOp,
    "add_field": AddFieldOp,
    "update_field": UpdateFieldOp,
    "rename_field": RenameFieldOp,
    "remove_field": RemoveFieldOp,
    "set_view": SetViewOp,
    "upsert_menu_item": UpsertMenuItemOp,
    "delete_menu_item": DeleteMenuItemOp,
    "set_permission": SetPermissionOp,
}


OP_ALIASES: dict[str, str] = {
    "collection.rename": "rename_collection",
    "field.rename": "rename_field",
}


def normalize_operations(
    raw_operations: list[Any],
    ctx: AppContext | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    operations: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_operations):
        if not isinstance(raw, dict):
            errors.append(
                {
                    "code": "VALIDATION_ERROR",
                    "message": "Операция должна быть JSON-объектом",
                    "details": {"index": index},
                },
            )
            continue
        raw_op_name = raw.get("op")
        op_name = (
            OP_ALIASES.get(raw_op_name, raw_op_name)
            if isinstance(raw_op_name, str)
            else raw_op_name
        )
        model_cls = OP_MODELS.get(op_name) if isinstance(op_name, str) else None
        if model_cls is None:
            errors.append(
                {
                    "code": "VALIDATION_ERROR",
                    "message": f"Неизвестная операция: {op_name!r}",
                    "details": {"index": index, "available": sorted(OP_MODELS)},
                },
            )
            continue
        candidate = {**raw, "op": op_name} if raw_op_name != op_name else raw
        try:
            model = model_cls.model_validate(candidate)
        except PydanticValidationError as exc:
            errors.append(
                {
                    "code": "VALIDATION_ERROR",
                    "message": f"Операция «{op_name}» некорректна",
                    "details": {
                        "index": index,
                        "errors": [
                            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
                            for error in exc.errors(include_url=False)
                        ],
                    },
                },
            )
            continue
        normalized = model.model_dump(exclude_unset=True)
        normalized["op"] = str(op_name)
        if isinstance(model, CollectionRef) and model.slug:
            normalized["slug"] = model.slug
        operations.append(normalized)
    return operations, errors




@dataclass
class SimField:
    key: str
    label: str
    type: str
    required: bool = False
    config: dict[str, Any] = field(default_factory=dict)
    order: int = 0
    field_id: int | None = None
    renamed_from: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "config": self.config or {},
            "order": self.order,
        }


@dataclass
class SimCollection:
    slug: str
    name: str
    description: str | None = None
    icon: str | None = None
    view: dict[str, Any] = field(default_factory=dict)
    schema_version: int = 1
    collection_id: int | None = None
    fields: list[SimField] = field(default_factory=list)
    is_new: bool = False
    deleted: bool = False
    renamed_from: str | None = None

    def field_by_key(self, key: str) -> SimField | None:
        return next((item for item in self.fields if item.key == key), None)

    def payload(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "view": self.view or {},
            "schema_version": self.schema_version,
            "fields": [
                item.payload() for item in sorted(self.fields, key=lambda entry: (entry.order, entry.key))
            ],
        }

    def signature(self) -> str:
        return _canonical(self.payload())


@dataclass
class SimMenu:
    label: str
    icon: str | None = None
    order: int = 0
    parent: str | None = None
    collection_slug: str | None = None
    menu_id: int | None = None
    is_new: bool = False
    deleted: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "icon": self.icon,
            "order": self.order,
            "parent": self.parent,
            "collection": self.collection_slug,
        }


@dataclass
class SimPermission:
    user_id: int
    user_email: str
    collection_slug: str
    can_read: bool
    can_write: bool
    permission_id: int | None = None
    deleted: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "user_email": self.user_email,
            "collection": self.collection_slug,
            "can_read": self.can_read,
            "can_write": self.can_write,
        }


@dataclass
class SimState:
    collections: dict[str, SimCollection] = field(default_factory=dict)
    menu: dict[str, SimMenu] = field(default_factory=dict)
    permissions: dict[tuple[int, str], SimPermission] = field(default_factory=dict)
    users: dict[str, int] = field(default_factory=dict)
    original_collections: dict[str, SimCollection] = field(default_factory=dict)
    original_menu: dict[str, SimMenu] = field(default_factory=dict)
    original_permissions: dict[tuple[int, str], SimPermission] = field(default_factory=dict)
    replaced: list[SimCollection] = field(default_factory=list)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def original_for_sim(state: SimState, sim: SimCollection) -> SimCollection | None:
    if sim.renamed_from is not None:
        original = state.original_collections.get(sim.renamed_from)
        if original is not None:
            return original
    return state.original_collections.get(sim.slug)


def original_for_slug(state: SimState, slug: str) -> SimCollection | None:
    direct = state.original_collections.get(slug)
    if direct is not None:
        return direct
    for sim in state.collections.values():
        if sim.slug == slug and sim.renamed_from is not None:
            return state.original_collections.get(sim.renamed_from)
    return None


async def load_state(session: AsyncSession) -> SimState:
    state = SimState()
    id_to_slug: dict[int, str] = {}
    for collection in (await session.scalars(
        select(Collection).options(selectinload(Collection.fields)),
    )).all():
        id_to_slug[collection.id] = collection.slug
        state.collections[collection.slug] = SimCollection(
            slug=collection.slug,
            name=collection.name,
            description=collection.description,
            icon=collection.icon,
            view=dict(collection.view or {}),
            schema_version=collection.schema_version,
            collection_id=collection.id,
            fields=[
                SimField(
                    key=item.key,
                    label=item.label,
                    type=item.type,
                    required=item.required,
                    config=dict(item.config or {}),
                    order=item.order,
                    field_id=item.id,
                )
                for item in collection.fields
            ],
        )
    menu_rows = list((await session.scalars(select(MenuItem).order_by(MenuItem.order, MenuItem.id))).all())
    label_by_id = {item.id: item.label for item in menu_rows}
    for item in menu_rows:
        state.menu[item.label] = SimMenu(
            label=item.label,
            icon=item.icon,
            order=item.order,
            parent=label_by_id.get(item.parent_id) if item.parent_id else None,
            collection_slug=id_to_slug.get(item.collection_id) if item.collection_id else None,
            menu_id=item.id,
        )
    for user in (await session.scalars(select(User))).all():
        state.users[user.email] = user.id
    for permission in (await session.scalars(select(CollectionPermission))).all():
        slug = id_to_slug.get(permission.collection_id)
        if slug is None:
            continue
        email = next(
            (address for address, user_id in state.users.items() if user_id == permission.user_id),
            "",
        )
        state.permissions[(permission.user_id, slug)] = SimPermission(
            user_id=permission.user_id,
            user_email=email,
            collection_slug=slug,
            can_read=permission.can_read,
            can_write=permission.can_write,
            permission_id=permission.id,
        )
    state.original_collections = copy.deepcopy(state.collections)
    state.original_menu = copy.deepcopy(state.menu)
    state.original_permissions = copy.deepcopy(state.permissions)
    return state


def apply_operations(
    state: SimState,
    ctx: AppContext,
    operations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for index, operation in enumerate(operations):
        try:
            _apply_one(state, ctx, operation)
        except CrmError as exc:
            details = {"index": index, "operation": operation.get("op")}
            if exc.details:
                details["details"] = exc.details
            errors.append({"code": exc.code, "message": exc.message, "details": details})
    return errors


def _apply_one(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    name = operation["op"]
    handler = _OPERATION_HANDLERS[name]
    handler(state, ctx, operation)


def _require_collection(state: SimState, slug: str) -> SimCollection:
    sim = state.collections.get(slug)
    if sim is None or sim.deleted:
        raise NotFound(f"Коллекция «{slug}» не найдена", details={"collection": slug})
    return sim


def _validate_field_settings(
    ctx: AppContext,
    *,
    key: str,
    field_type: str,
    config: dict[str, Any],
    available_keys: set[str],
    state: SimState | None = None,
    collection_sim: SimCollection | None = None,
) -> None:
    module = ctx.registry.require(field_type)
    assert module.manifest is not None
    schema_errors = validate_json_schema(module_config(config), module.manifest.config_schema)
    if schema_errors:
        raise ValidationError(
            f"Конфигурация поля «{key}» не соответствует схеме модуля «{field_type}»",
            details={"field": key, "module": field_type, "errors": schema_errors},
        )
    if "unique" in config and not isinstance(config["unique"], bool):
        raise ValidationError(
            f"Настройка unique поля «{key}» должна быть логической",
            details={"field": key, "setting": "unique"},
        )
    if "indexed" in config and not isinstance(config["indexed"], bool):
        raise ValidationError(
            f"Настройка indexed поля «{key}» должна быть логической",
            details={"field": key, "setting": "indexed"},
        )
    if "max_length" in config:
        max_length = config["max_length"]
        if (
            not isinstance(max_length, int)
            or isinstance(max_length, bool)
            or max_length < 1
        ):
            raise ValidationError(
                f"Настройка max_length поля «{key}» должна быть целым числом больше нуля",
                details={"field": key, "setting": "max_length"},
            )
    computed = config.get("computed")
    if computed is not None:
        if not isinstance(computed, str) or not computed.strip():
            raise ValidationError(
                f"Настройка computed поля «{key}» должна быть непустой строкой",
                details={"field": key, "setting": "computed"},
            )
        try:
            expression = parse_expression(computed)
        except ExpressionError as exc:
            raise ValidationError(
                f"Выражение computed поля «{key}» некорректно: {exc}",
                details={"field": key, "setting": "computed", "computed": computed},
            ) from exc
        referenced = expression_fields(expression)
        if key in referenced:
            raise ValidationError(
                f"Вычисляемое поле «{key}» не может ссылаться на себя",
                details={"field": key, "setting": "computed", "computed": computed},
            )
        unknown = sorted(referenced - available_keys)
        if unknown:
            raise ValidationError(
                f"Вычисляемое поле «{key}» ссылается на неизвестные поля: {', '.join(unknown)}",
                details={
                    "field": key,
                    "setting": "computed",
                    "unknown": unknown,
                },
            )
        if config.get("default") is not None:
            raise ValidationError(
                f"Поле «{key}» не может одновременно иметь default и computed",
                details={"field": key, "setting": "computed"},
            )
    if "default" in config and computed is None:
        default_value = config["default"]
        max_length = config.get("max_length")
        if (
            isinstance(max_length, int)
            and not isinstance(max_length, bool)
            and max_length > 0
            and isinstance(default_value, (str, list, tuple, dict))
            and len(default_value) > max_length
        ):
            raise ValidationError(
                f"Значение по умолчанию поля «{key}» длиннее {max_length} символов",
                details={"field": key, "setting": "default"},
            )
        if not is_empty_value(default_value):
            try:
                ctx.registry.validate_value(field_type, default_value, config)
            except CrmError as exc:
                raise ValidationError(
                    f"Значение по умолчанию поля «{key}» некорректно: {exc.message}",
                    details={"field": key, "setting": "default"},
                ) from exc
    if field_type in relations.RELATION_TYPES and state is not None:
        _validate_relation_settings(
            state,
            collection_sim,
            key=key,
            field_type=field_type,
            config=config,
        )


def _relation_target_sim(
    state: SimState,
    collection_sim: SimCollection | None,
    slug: str,
) -> SimCollection | None:
    if collection_sim is not None and collection_sim.slug == slug:
        return collection_sim
    sim = state.collections.get(slug)
    if sim is not None and not sim.deleted:
        return sim
    return None


def _validate_relation_settings(
    state: SimState,
    collection_sim: SimCollection | None,
    *,
    key: str,
    field_type: str,
    config: dict[str, Any],
) -> None:
    collection_slug = collection_sim.slug if collection_sim is not None else None
    if field_type in relations.REF_TYPES:
        target_slug = relations.target_of_config(config)
        if target_slug is None:
            raise ValidationError(
                f"Для поля «{key}» не задана целевая коллекция",
                details={"field": key, "setting": "target"},
            )
        if _relation_target_sim(state, collection_sim, target_slug) is None:
            raise InvalidReference(
                f"Целевая коллекция «{target_slug}» не найдена",
                details={
                    "field": key,
                    "collection": collection_slug,
                    "target": target_slug,
                },
            )
        rule = relations.on_delete_of_config(config)
        if rule not in relations.ON_DELETE_RULES:
            raise ValidationError(
                f"Недопустимое правило on_delete поля «{key}»",
                details={"field": key, "setting": "on_delete"},
            )
        return
    if field_type == "lookup":
        ref_key = relations.lookup_ref_of_config(config)
        source_key = relations.lookup_source_of_config(config)
        if not ref_key or not source_key:
            raise ValidationError(
                f"Для поля «{key}» нужны настройки ref и field",
                details={"field": key, "module": field_type},
            )
        local_field = collection_sim.field_by_key(ref_key) if collection_sim is not None else None
        if local_field is None or local_field.type not in relations.REF_TYPES:
            raise ValidationError(
                f"Поле «{key}» ссылается на несуществующее поле-ссылку «{ref_key}»",
                details={"field": key, "ref": ref_key},
            )
        target_slug = relations.field_target(local_field)
        target_sim = (
            _relation_target_sim(state, collection_sim, target_slug)
            if target_slug is not None
            else None
        )
        if target_sim is None:
            raise InvalidReference(
                f"Целевая коллекция «{target_slug}» не найдена",
                details={"field": key, "target": target_slug},
            )
        source_field = target_sim.field_by_key(source_key)
        if source_field is None or source_field.type in relations.READ_ONLY_TYPES:
            raise ValidationError(
                f"Поле-источник «{source_key}» не найдено в коллекции «{target_sim.slug}»",
                details={
                    "field": key,
                    "source_field": source_key,
                    "target": target_sim.slug,
                },
            )
        return
    if field_type == "rollup":
        function = config.get("function")
        if function not in relations.ROLLUP_FUNCTIONS:
            raise ValidationError(
                f"Недопустимая функция rollup поля «{key}»",
                details={"field": key, "setting": "function"},
            )
        source_key = relations.rollup_field_of_config(config)
        if function != "count" and not source_key:
            raise ValidationError(
                f"Для поля «{key}» не задано поле для агрегата",
                details={"field": key, "setting": "field"},
            )
        ref_key = relations.rollup_ref_of_config(config)
        reverse_key = relations.rollup_reverse_of_config(config)
        rollup_target: SimCollection | None = None
        local_field = (
            collection_sim.field_by_key(ref_key)
            if ref_key and collection_sim is not None
            else None
        )
        if local_field is not None and local_field.type in relations.REF_TYPES:
            target_slug = relations.field_target(local_field)
            rollup_target = (
                _relation_target_sim(state, collection_sim, target_slug)
                if target_slug is not None
                else None
            )
            if rollup_target is None:
                raise InvalidReference(
                    f"Целевая коллекция «{target_slug}» не найдена",
                    details={"field": key, "target": target_slug},
                )
        else:
            effective_reverse = reverse_key or (
                ref_key if relations.target_of_config(config) else None
            )
            if effective_reverse is None:
                raise ValidationError(
                    f"Для поля «{key}» не задана связь ref или reverse",
                    details={"field": key, "module": field_type},
                )
            target_slug = relations.target_of_config(config)
            if target_slug is None:
                raise ValidationError(
                    f"Для обратной связи поля «{key}» не задана целевая коллекция",
                    details={"field": key, "setting": "target"},
                )
            rollup_target = _relation_target_sim(state, collection_sim, target_slug)
            if rollup_target is None:
                raise InvalidReference(
                    f"Целевая коллекция «{target_slug}» не найдена",
                    details={"field": key, "target": target_slug},
                )
            reverse_field = rollup_target.field_by_key(effective_reverse)
            if reverse_field is None or reverse_field.type not in relations.REF_TYPES:
                raise ValidationError(
                    f"Поле обратной связи «{effective_reverse}» не найдено в коллекции «{target_slug}»",
                    details={
                        "field": key,
                        "reverse": effective_reverse,
                        "target": target_slug,
                    },
                )
            if relations.field_target(reverse_field) != collection_slug:
                raise ValidationError(
                    f"Поле обратной связи «{effective_reverse}» ссылается на другую коллекцию",
                    details={
                        "field": key,
                        "reverse": effective_reverse,
                        "target": target_slug,
                    },
                )
        if source_key and rollup_target is not None:
            source_field = rollup_target.field_by_key(source_key)
            if source_field is None or source_field.type in relations.READ_ONLY_TYPES:
                raise ValidationError(
                    f"Поле-источник «{source_key}» не найдено в коллекции «{rollup_target.slug}»",
                    details={
                        "field": key,
                        "source_field": source_key,
                        "target": rollup_target.slug,
                    },
                )


def _make_field(
    ctx: AppContext,
    *,
    key: str,
    label: str,
    field_type: str,
    required: bool,
    config: dict[str, Any],
    order: int,
    available_keys: set[str],
    state: SimState | None = None,
    collection_sim: SimCollection | None = None,
) -> SimField:
    resolved_config = dict(config or {})
    _validate_field_settings(
        ctx,
        key=key,
        field_type=field_type,
        config=resolved_config,
        available_keys=available_keys,
        state=state,
        collection_sim=collection_sim,
    )
    return SimField(
        key=key,
        label=label,
        type=field_type,
        required=required,
        config=resolved_config,
        order=order,
    )


def _create_collection(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    slug = operation["slug"]
    existing = state.collections.get(slug)
    if existing is not None and not existing.deleted:
        raise NameConflict(
            f"Коллекция «{slug}» уже существует",
            details={"collection": slug},
        )
    if existing is not None:
        state.replaced.append(existing)
    sim = SimCollection(
        slug=slug,
        name=operation["name"],
        description=operation.get("description"),
        icon=operation.get("icon"),
        view=dict(operation.get("view") or {}),
        is_new=True,
    )
    specs = operation.get("fields") or []
    known_keys = {spec["key"] for spec in specs}
    seen: set[str] = set()
    for index, spec in enumerate(specs):
        key = spec["key"]
        if key in seen:
            raise NameConflict(
                f"Поле «{key}» уже существует в коллекции «{slug}»",
                details={"collection": slug, "field": key},
            )
        seen.add(key)
        sim.fields.append(
            _make_field(
                ctx,
                key=key,
                label=spec["label"],
                field_type=spec["type"],
                required=bool(spec.get("required", False)),
                config=spec.get("config") or {},
                order=spec.get("order") if spec.get("order") is not None else index,
                available_keys=known_keys,
                state=state,
                collection_sim=sim,
            ),
        )
    state.collections[slug] = sim


def _update_collection(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    for attribute in ("name", "icon"):
        if attribute in operation and operation[attribute] is not None:
            setattr(sim, attribute, operation[attribute])
    if "description" in operation:
        sim.description = operation["description"]


def _rename_collection(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    new_slug = operation["new_slug"]
    if new_slug == sim.slug:
        raise ValidationError(
            f"Слаг коллекции «{sim.slug}» уже совпадает с новым",
            details={"collection": sim.slug, "new_slug": new_slug},
        )
    if new_slug in state.collections:
        raise NameConflict(
            f"Коллекция «{new_slug}» уже существует",
            details={"collection": new_slug},
        )
    old_slug = sim.slug
    del state.collections[old_slug]
    sim.renamed_from = sim.renamed_from or old_slug
    sim.slug = new_slug
    state.collections[new_slug] = sim
    for menu_item in state.menu.values():
        if menu_item.collection_slug == old_slug:
            menu_item.collection_slug = new_slug
    for key in list(state.permissions):
        permission = state.permissions[key]
        if permission.collection_slug != old_slug:
            continue
        del state.permissions[key]
        permission.collection_slug = new_slug
        state.permissions[(key[0], new_slug)] = permission


def _delete_collection(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    sim.deleted = True
    for menu_item in state.menu.values():
        if menu_item.collection_slug == sim.slug:
            menu_item.deleted = True


def _add_field(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    key = operation["key"]
    if sim.field_by_key(key) is not None:
        raise NameConflict(
            f"Поле «{key}» уже существует в коллекции «{sim.slug}»",
            details={"collection": sim.slug, "field": key},
        )
    order = operation.get("order")
    if order is None:
        order = max((item.order for item in sim.fields), default=-1) + 1
    available = {item.key for item in sim.fields} | {key}
    sim.fields.append(
        _make_field(
            ctx,
            key=key,
            label=operation["label"],
            field_type=operation["type"],
            required=bool(operation.get("required", False)),
            config=operation.get("config") or {},
            order=order,
            available_keys=available,
            state=state,
            collection_sim=sim,
        ),
    )


def _update_field(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    field = sim.field_by_key(operation["key"])
    if field is None:
        raise NotFound(
            f"Поле «{operation['key']}» не найдено в коллекции «{sim.slug}»",
            details={"collection": sim.slug, "field": operation["key"]},
        )
    new_key = operation.get("new_key")
    if operation.get("op") == "rename_field" and new_key == field.key:
        raise ValidationError(
            f"Новый ключ поля «{field.key}» совпадает с текущим",
            details={"field": field.key, "new_key": new_key},
        )
    if new_key and new_key != field.key:
        if sim.field_by_key(new_key) is not None:
            raise NameConflict(
                f"Поле «{new_key}» уже существует в коллекции «{sim.slug}»",
                details={"collection": sim.slug, "field": new_key},
            )
        field.renamed_from = field.renamed_from or field.key
        field.key = new_key
    new_type = operation.get("type")
    if new_type is not None and new_type != field.type:
        field.type = new_type
    if "config" in operation and operation["config"] is not None:
        field.config = dict(operation["config"])
    if "label" in operation and operation["label"] is not None:
        field.label = operation["label"]
    if "required" in operation and operation["required"] is not None:
        field.required = bool(operation["required"])
    if "order" in operation and operation["order"] is not None:
        field.order = int(operation["order"])
    available = {item.key for item in sim.fields}
    _validate_field_settings(
        ctx,
        key=field.key,
        field_type=field.type,
        config=dict(field.config or {}),
        available_keys=available,
        state=state,
        collection_sim=sim,
    )


def _remove_field(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    field = sim.field_by_key(operation["key"])
    if field is None:
        raise NotFound(
            f"Поле «{operation['key']}» не найдено в коллекции «{sim.slug}»",
            details={"collection": sim.slug, "field": operation["key"]},
        )
    sim.fields.remove(field)


def _set_view(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    view = operation.get("view")
    if not isinstance(view, dict):
        raise ValidationError("Представление должно быть JSON-объектом", details={"collection": sim.slug})
    sim.view = dict(view)


def _menu_cycle(state: SimState, sim: SimMenu, parent_label: str) -> bool:
    current: str | None = parent_label
    seen: set[str] = set()
    while current is not None:
        if current == sim.label:
            return True
        if current in seen:
            return True
        seen.add(current)
        parent_sim = state.menu.get(current)
        if parent_sim is None:
            return False
        current = parent_sim.parent
    return False


def _upsert_menu_item(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    label = operation["label"]
    sim = state.menu.get(label)
    if sim is not None and operation.get("id") is not None and sim.menu_id != operation["id"]:
        raise NameConflict(
            f"Пункт меню «{label}» уже существует",
            details={"menu": label},
        )
    if sim is None and operation.get("id") is not None:
        sim = next(
            (item for item in state.menu.values() if item.menu_id == operation["id"]),
            None,
        )
    if operation.get("parent_id") is not None:
        parent = next(
            (item for item in state.menu.values() if item.menu_id == operation["parent_id"]),
            None,
        )
        if parent is None:
            raise InvalidReference(
                f"Родительский пункт меню {operation['parent_id']} не найден",
                details={"parent_id": operation["parent_id"]},
            )
        operation = {**operation, "parent": parent.label}
    if sim is None:
        sim = SimMenu(label=label, order=operation.get("order") or 0, is_new=True)
        state.menu[label] = sim
    elif sim.label != label:
        if state.menu.get(label) is not None:
            raise NameConflict(f"Пункт меню «{label}» уже существует", details={"menu": label})
        old_label = sim.label
        del state.menu[old_label]
        sim.label = label
        state.menu[label] = sim
        for child in state.menu.values():
            if child.parent == old_label:
                child.parent = label
    sim.deleted = False
    if "icon" in operation:
        sim.icon = operation["icon"]
    if operation.get("order") is not None:
        sim.order = int(operation["order"])
    if "collection" in operation:
        slug = operation["collection"]
        if slug is not None:
            collection = state.collections.get(slug)
            if collection is None or collection.deleted:
                raise InvalidReference(
                    f"Коллекция «{slug}» не найдена",
                    details={"collection": slug},
                )
        sim.collection_slug = slug
    if "parent" in operation:
        parent_label = operation["parent"]
        if parent_label is not None:
            if state.menu.get(parent_label) is None:
                raise InvalidReference(
                    f"Родительский пункт меню «{parent_label}» не найден",
                    details={"menu": parent_label},
                )
            if _menu_cycle(state, sim, parent_label):
                raise InvalidReference(
                    "Цикл в родителях пункта меню",
                    details={
                        "menu": sim.label,
                        "parent": parent_label,
                        "code": "menu_cycle",
                    },
                )
        sim.parent = parent_label


def _delete_menu_item(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = None
    if operation.get("label"):
        sim = state.menu.get(operation["label"])
    if sim is None and operation.get("id") is not None:
        sim = next((item for item in state.menu.values() if item.menu_id == operation["id"]), None)
    if sim is None:
        raise NotFound(
            "Пункт меню не найден",
            details={"label": operation.get("label"), "id": operation.get("id")},
        )
    _mark_menu_deleted(state, sim, set())


def _mark_menu_deleted(state: SimState, sim: SimMenu, visited: set[str]) -> None:
    if sim.label in visited:
        return
    visited.add(sim.label)
    sim.deleted = True
    for child in state.menu.values():
        if child.parent == sim.label and not child.deleted:
            _mark_menu_deleted(state, child, visited)


def _set_permission(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    email = operation["user_email"].strip().lower()
    user_id = state.users.get(email)
    if user_id is None:
        raise InvalidReference(
            f"Пользователь «{email}» не найден",
            details={"user_email": email},
        )
    key = (user_id, sim.slug)
    permission = state.permissions.get(key)
    can_read = bool(operation.get("can_read", True))
    can_write = bool(operation.get("can_write", False))
    if not can_read and not can_write:
        if permission is None:
            return
        permission.deleted = True
        return
    if can_write:
        can_read = True
    if permission is None:
        state.permissions[key] = SimPermission(
            user_id=user_id,
            user_email=email,
            collection_slug=sim.slug,
            can_read=can_read,
            can_write=can_write,
        )
    else:
        permission.can_read = can_read
        permission.can_write = can_write
        permission.deleted = False


_OPERATION_HANDLERS = {
    "create_collection": _create_collection,
    "update_collection": _update_collection,
    "rename_collection": _rename_collection,
    "delete_collection": _delete_collection,
    "add_field": _add_field,
    "update_field": _update_field,
    "rename_field": _update_field,
    "remove_field": _remove_field,
    "set_view": _set_view,
    "upsert_menu_item": _upsert_menu_item,
    "delete_menu_item": _delete_menu_item,
    "set_permission": _set_permission,
}




def compute_diff(state: SimState) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for slug, sim in state.collections.items():
        original = original_for_sim(state, sim)
        if sim.is_new and not sim.deleted:
            changes.append(
                {
                    "kind": "collection.create",
                    "collection": slug,
                    "after": sim.payload(),
                    "destructive": False,
                },
            )
            continue
        if sim.deleted:
            if original is not None and not original.deleted:
                changes.append(
                    {
                        "kind": "collection.delete",
                        "collection": slug,
                        "before": original.payload(),
                        "destructive": True,
                    },
                )
            continue
        if original is None:
            continue
        if original.slug != sim.slug:
            changes.append(
                {
                    "kind": "collection.rename",
                    "collection": slug,
                    "before": original.payload(),
                    "after": sim.payload(),
                    "destructive": False,
                },
            )
        if _collection_meta(original) != _collection_meta(sim):
            changes.append(
                {
                    "kind": "collection.update",
                    "collection": slug,
                    "before": _collection_meta(original),
                    "after": _collection_meta(sim),
                    "destructive": False,
                },
            )
        changes.extend(_field_changes(original, sim))

    for sim in state.replaced:
        changes.append(
            {
                "kind": "collection.delete",
                "collection": sim.slug,
                "before": sim.payload(),
                "destructive": True,
            },
        )

    slug_alias: dict[str, str] = {}
    for sim in state.collections.values():
        original_sim = original_for_sim(state, sim)
        if original_sim is not None and original_sim.slug != sim.slug:
            slug_alias[sim.slug] = original_sim.slug

    active_menu = {label: item for label, item in state.menu.items() if not item.deleted}
    for label, menu_sim in state.menu.items():
        original_menu = state.original_menu.get(label)
        if menu_sim.deleted:
            if original_menu is not None:
                changes.append(
                    {
                        "kind": "menu.delete",
                        "menu": label,
                        "before": original_menu.payload(),
                        "destructive": False,
                    },
                )
            continue
        if label not in active_menu:
            continue
        if original_menu is None:
            changes.append(
                {
                    "kind": "menu.upsert",
                    "menu": label,
                    "after": menu_sim.payload(),
                    "destructive": False,
                },
            )
        elif original_menu.payload() != menu_sim.payload():
            old_payload = original_menu.payload()
            new_payload = menu_sim.payload()
            old_collection = old_payload.get("collection")
            new_collection = new_payload.get("collection")
            collection_renamed = (
                isinstance(new_collection, str)
                and slug_alias.get(new_collection) == old_collection
            )
            rest_same = (
                old_payload.get("label") == new_payload.get("label")
                and old_payload.get("icon") == new_payload.get("icon")
                and old_payload.get("order") == new_payload.get("order")
                and old_payload.get("parent") == new_payload.get("parent")
            )
            if rest_same and collection_renamed:
                continue
            changes.append(
                {
                    "kind": "menu.update",
                    "menu": label,
                    "before": old_payload,
                    "after": new_payload,
                    "destructive": False,
                },
            )
    for label, original_menu in state.original_menu.items():
        if label not in state.menu and not original_menu.deleted:
            changes.append(
                {
                    "kind": "menu.delete",
                    "menu": label,
                    "before": original_menu.payload(),
                    "destructive": False,
                },
            )

    def _original_permission(key: tuple[int, str]) -> SimPermission | None:
        direct = state.original_permissions.get(key)
        if direct is not None:
            return direct
        alias = slug_alias.get(key[1])
        if alias is None:
            return None
        return state.original_permissions.get((key[0], alias))

    active_permissions = {
        key: value for key, value in state.permissions.items() if not value.deleted
    }
    matched_original: set[tuple[int, str]] = set()
    for key, permission_sim in active_permissions.items():
        original_permission = _original_permission(key)
        if original_permission is not None:
            matched_original.add((key[0], original_permission.collection_slug))
        if original_permission is None:
            changes.append(
                {
                    "kind": "permission.set",
                    "permission": permission_sim.payload(),
                    "destructive": False,
                },
            )
        elif original_permission.payload() != permission_sim.payload():
            changes.append(
                {
                    "kind": "permission.set",
                    "permission": permission_sim.payload(),
                    "before": original_permission.payload(),
                    "destructive": False,
                },
            )
    for key, original_permission in state.original_permissions.items():
        if key in active_permissions or key in matched_original:
            continue
        changes.append(
            {
                "kind": "permission.revoke",
                "permission": original_permission.payload(),
                "destructive": False,
            },
        )
    return changes


def _collection_meta(sim: SimCollection) -> dict[str, Any]:
    return {
        "name": sim.name,
        "description": sim.description,
        "icon": sim.icon,
        "view": sim.view or {},
    }


def _field_changes(original: SimCollection, sim: SimCollection) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    original_fields = {item.key: item for item in original.fields}
    current_fields = {item.key: item for item in sim.fields}
    for key, item in current_fields.items():
        previous = original_fields.get(item.renamed_from or key)
        if previous is None:
            changes.append(
                {
                    "kind": "field.add",
                    "collection": sim.slug,
                    "field": key,
                    "after": item.payload(),
                    "destructive": False,
                },
            )
            continue
        if previous.type != item.type:
            changes.append(
                {
                    "kind": "field.type_change",
                    "collection": sim.slug,
                    "field": key,
                    "before": previous.payload(),
                    "after": item.payload(),
                    "destructive": True,
                },
            )
            continue
        if previous.payload() != item.payload():
            changes.append(
                {
                    "kind": "field.rename" if previous.key != item.key else "field.update",
                    "collection": sim.slug,
                    "field": key,
                    "before": previous.payload(),
                    "after": item.payload(),
                    "destructive": False,
                },
            )
    for key, previous in original_fields.items():
        if key in current_fields:
            continue
        if any(item.renamed_from == key for item in sim.fields):
            continue
        changes.append(
            {
                "kind": "field.remove",
                "collection": sim.slug,
                "field": key,
                "before": previous.payload(),
                "destructive": True,
            },
        )
    return changes


async def count_records_with_values(session: AsyncSession, collection_id: int | None, key: str) -> int:
    if collection_id is None:
        return 0
    total = 0
    rows = (await session.execute(
        select(Record.data).where(Record.collection_id == collection_id),
    )).scalars()
    for record_data in rows:
        value = (record_data or {}).get(key)
        if not is_empty_value(value):
            total += 1
    return total


async def count_records(session: AsyncSession, collection_id: int | None) -> int:
    if collection_id is None:
        return 0
    return int(
        await session.scalar(
            select(func.count()).select_from(Record).where(Record.collection_id == collection_id),
        )
        or 0,
    )


async def records_with_values(
    session: AsyncSession,
    collection_id: int | None,
    key: str,
) -> list[tuple[int, Any]]:
    if collection_id is None:
        return []
    found: list[tuple[int, Any]] = []
    for record in (await session.scalars(
        select(Record).where(Record.collection_id == collection_id),
    )).all():
        value = (record.data or {}).get(key)
        if not is_empty_value(value):
            found.append((record.id, value))
    return found


def try_migrate_value(
    ctx: AppContext,
    handler: Any | None,
    new_type: str,
    value: Any,
    config: dict[str, Any],
) -> tuple[bool, Any]:
    if handler is None:
        return False, None
    try:
        migrated = ctx.registry.migrate_value(handler, value, config)
    except CrmError:
        return False, None
    if migrated is None:
        return False, None
    try:
        return True, ctx.registry.validate_value(new_type, migrated, config)
    except CrmError:
        return False, None


async def _constraint_change_warnings(
    session: AsyncSession,
    state: SimState,
    change: dict[str, Any],
) -> list[dict[str, Any]]:
    after = change.get("after") or {}
    before = change.get("before")
    before_payload = before if isinstance(before, dict) else None
    after_config = after.get("config") or {}
    before_config = (before_payload or {}).get("config") or {}
    collection = original_for_slug(state, str(change.get("collection") or ""))
    collection_id = collection.collection_id if collection is not None else None
    if collection_id is None:
        return []
    source_key = str((before_payload or {}).get("key") or change.get("field") or after.get("key"))
    warnings: list[dict[str, Any]] = []
    required_now = bool(after.get("required"))
    required_before = bool((before_payload or {}).get("required"))
    if required_now and not required_before:
        empty_ids: list[int] = []
        for record in (await session.scalars(
            select(Record).where(Record.collection_id == collection_id).order_by(Record.id),
        )).all():
            value = (record.data or {}).get(source_key)
            if is_empty_value(value):
                empty_ids.append(record.id)
        if empty_ids:
            warnings.append(
                {
                    "code": "FIELD_CONSTRAINT_VIOLATION",
                    "constraint": "required",
                    "collection": change.get("collection"),
                    "field": change.get("field"),
                    "records": len(empty_ids),
                    "record_ids": empty_ids[:20],
                    "message": (
                        f"Поле «{change.get('field')}» станет обязательным; "
                        f"записей с пустым значением: {len(empty_ids)}"
                    ),
                },
            )
    unique_now = bool(after_config.get("unique"))
    unique_before = bool(before_config.get("unique"))
    if unique_now and not unique_before:
        groups: dict[str, list[int]] = {}
        for record in (await session.scalars(
            select(Record).where(Record.collection_id == collection_id).order_by(Record.id),
        )).all():
            value = (record.data or {}).get(source_key)
            if is_empty_value(value):
                continue
            token = _canonical(value)
            groups.setdefault(token, []).append(record.id)
        duplicates = {token: ids for token, ids in groups.items() if len(ids) > 1}
        if duplicates:
            duplicate_ids = sorted(
                record_id for ids in duplicates.values() for record_id in ids
            )
            warnings.append(
                {
                    "code": "FIELD_CONSTRAINT_VIOLATION",
                    "constraint": "unique",
                    "collection": change.get("collection"),
                    "field": change.get("field"),
                    "duplicates": len(duplicates),
                    "records": len(duplicate_ids),
                    "record_ids": duplicate_ids[:20],
                    "message": (
                        f"Поле «{change.get('field')}» станет уникальным; "
                        f"дублирующихся значений: {len(duplicates)}, "
                        f"записей затронуто: {len(duplicate_ids)}"
                    ),
                },
            )
    return warnings


async def compute_warnings(
    session: AsyncSession,
    ctx: AppContext,
    state: SimState,
    changes: list[dict[str, Any]],
    draft: Draft | None = None,
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    for change in changes:
        if change["kind"] in {"field.add", "field.update", "field.rename", "field.type_change"}:
            warnings.extend(await _constraint_change_warnings(session, state, change))
        if change["kind"] == "field.remove":
            collection = original_for_slug(state, change["collection"])
            count = await count_records_with_values(
                session,
                collection.collection_id if collection else None,
                change["field"],
            )
            warnings.append(
                {
                    "code": "FIELD_DATA_LOSS",
                    "collection": change["collection"],
                    "field": change["field"],
                    "records_with_values": count,
                    "message": (
                        f"Поле «{change['field']}» будет удалено; "
                        f"ключ исчезнет из записей, записей с непустыми значениями: {count}"
                    ),
                },
            )
        elif change["kind"] == "field.type_change":
            collection = original_for_slug(state, change["collection"])
            collection_id = collection.collection_id if collection else None
            count = await count_records_with_values(
                session,
                collection_id,
                change["field"],
            )
            migration = ctx.registry.resolve_value_migration(
                change["before"]["type"],
                change["after"]["type"],
            )
            non_convertible_ids: list[int] = []
            non_convertible_count = 0
            if migration is None:
                non_convertible_count = count
                non_convertible_ids = [
                    record_id
                    for record_id, _value in await records_with_values(
                        session,
                        collection_id,
                        change["field"],
                    )
                ]
            else:
                new_config = change["after"].get("config") or {}
                for record_id, value in await records_with_values(
                    session,
                    collection_id,
                    change["field"],
                ):
                    converted, _migrated = try_migrate_value(
                        ctx,
                        migration,
                        change["after"]["type"],
                        value,
                        new_config,
                    )
                    if not converted:
                        non_convertible_count += 1
                        non_convertible_ids.append(record_id)
            sample_ids = non_convertible_ids[:5]
            if migration is None:
                tail = f"; обработчика миграции нет, значения ({count}) будут сброшены"
            elif non_convertible_count:
                tail = (
                    "; значения будут мигрированы модулем поля, но не конвертируются: "
                    f"{non_convertible_count} (записи: "
                    f"{', '.join(str(record_id) for record_id in sample_ids)}), "
                    "при подтверждении станут null"
                )
            else:
                tail = "; значения будут мигрированы модулем поля"
            warnings.append(
                {
                    "code": "FIELD_TYPE_CHANGE",
                    "collection": change["collection"],
                    "field": change["field"],
                    "from": change["before"]["type"],
                    "to": change["after"]["type"],
                    "records_with_values": count,
                    "migration_available": migration is not None,
                    "values_reset": migration is None,
                    "non_convertible_count": non_convertible_count,
                    "non_convertible_ids": sample_ids,
                    "message": (
                        f"Тип поля «{change['field']}» меняется с "
                        f"«{change['before']['type']}» на «{change['after']['type']}»"
                        + tail
                    ),
                },
            )
        elif change["kind"] == "collection.delete":
            collection = original_for_slug(state, change["collection"])
            records = await count_records(session, collection.collection_id if collection else None)
            warnings.append(
                {
                    "code": "COLLECTION_DELETE",
                    "collection": change["collection"],
                    "records": records,
                    "message": (
                        f"Коллекция «{change['collection']}» будет удалена вместе с "
                        f"записями: {records}"
                    ),
                },
            )
    if draft is not None and draft.rollback_version is not None and draft.collection_id is not None:
        target_collection = await session.get(Collection, draft.collection_id)
        if target_collection is not None:
            snapshot = await session.scalar(
                select(DataSnapshot)
                .where(
                    DataSnapshot.collection_id == target_collection.id,
                    DataSnapshot.version == draft.rollback_version,
                )
                .order_by(DataSnapshot.id.desc()),
            )
            if snapshot is None:
                warnings.append(
                    {
                        "code": "ROLLBACK_DATA_MISSING",
                        "collection": target_collection.slug,
                        "version": draft.rollback_version,
                        "message": (
                            f"Снапшот данных версии {draft.rollback_version} отсутствует: "
                            "значения полей не будут восстановлены"
                        ),
                    },
                )
            else:
                record_count = len(snapshot.records or [])
                warnings.append(
                    {
                        "code": "ROLLBACK_DATA_RESTORE",
                        "collection": target_collection.slug,
                        "version": draft.rollback_version,
                        "records": record_count,
                        "message": (
                            f"Значения полей будут восстановлены из снапшота версии "
                            f"{draft.rollback_version}: записей {record_count}"
                        ),
                    },
                )
    return warnings
