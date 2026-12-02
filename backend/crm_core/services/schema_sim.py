"""Draft operations: validation, in-memory schema simulation, diff and warnings."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import CrmError, InvalidReference, NameConflict, NotFound, ValidationError
from ..fields.jsonschema import validate_json_schema
from ..models import Collection, CollectionPermission, MenuItem, Record, User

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
    "delete_collection": DeleteCollectionOp,
    "add_field": AddFieldOp,
    "update_field": UpdateFieldOp,
    "remove_field": RemoveFieldOp,
    "set_view": SetViewOp,
    "upsert_menu_item": UpsertMenuItemOp,
    "delete_menu_item": DeleteMenuItemOp,
    "set_permission": SetPermissionOp,
}


def normalize_operations(
    raw_operations: list[Any],
    ctx: AppContext | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate raw operations and return ``(operations, errors)``."""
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
        op_name = raw.get("op")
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
        try:
            model = model_cls.model_validate(raw)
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
        normalized["op"] = op_name
        if isinstance(model, CollectionRef) and model.slug:
            normalized["slug"] = model.slug
        operations.append(normalized)
    return operations, errors


# --- simulated state -------------------------------------------------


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


def load_state(session: Session) -> SimState:
    state = SimState()
    id_to_slug: dict[int, str] = {}
    for collection in session.scalars(select(Collection)).all():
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
    menu_rows = list(session.scalars(select(MenuItem).order_by(MenuItem.order, MenuItem.id)).all())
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
    for user in session.scalars(select(User)).all():
        state.users[user.email] = user.id
    for permission in session.scalars(select(CollectionPermission)).all():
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


def _make_field(
    ctx: AppContext,
    *,
    key: str,
    label: str,
    field_type: str,
    required: bool,
    config: dict[str, Any],
    order: int,
) -> SimField:
    module = ctx.registry.require(field_type)
    assert module.manifest is not None
    schema_errors = validate_json_schema(config or {}, module.manifest.config_schema)
    if schema_errors:
        raise ValidationError(
            f"Конфигурация поля «{key}» не соответствует схеме модуля «{field_type}»",
            details={"field": key, "module": field_type, "errors": schema_errors},
        )
    return SimField(
        key=key,
        label=label,
        type=field_type,
        required=required,
        config=dict(config or {}),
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
    seen: set[str] = set()
    for index, spec in enumerate(operation.get("fields") or []):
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
            ),
        )
    state.collections[slug] = sim


def _update_collection(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    sim = _require_collection(state, operation["slug"])
    for attribute in ("name", "description", "icon"):
        if attribute in operation and operation[attribute] is not None:
            setattr(sim, attribute, operation[attribute])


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
    sim.fields.append(
        _make_field(
            ctx,
            key=key,
            label=operation["label"],
            field_type=operation["type"],
            required=bool(operation.get("required", False)),
            config=operation.get("config") or {},
            order=order,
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
    module = ctx.registry.require(field.type)
    assert module.manifest is not None
    schema_errors = validate_json_schema(field.config or {}, module.manifest.config_schema)
    if schema_errors:
        raise ValidationError(
            f"Конфигурация поля «{field.key}» не соответствует схеме модуля «{field.type}»",
            details={"field": field.key, "module": field.type, "errors": schema_errors},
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


def _upsert_menu_item(state: SimState, ctx: AppContext, operation: dict[str, Any]) -> None:
    label = operation["label"]
    sim = state.menu.get(label)
    if sim is None and operation.get("id") is not None:
        sim = next(
            (item for item in state.menu.values() if item.menu_id == operation["id"]),
            None,
        )
    if sim is None and operation.get("parent_id") is not None:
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
        del state.menu[sim.label]
        sim.label = label
        state.menu[label] = sim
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
            if parent_label == sim.label:
                raise InvalidReference(
                    "Пункт меню не может быть родителем самому себе",
                    details={"menu": sim.label},
                )
            if state.menu.get(parent_label) is None:
                raise InvalidReference(
                    f"Родительский пункт меню «{parent_label}» не найден",
                    details={"menu": parent_label},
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
    _mark_menu_deleted(state, sim)


def _mark_menu_deleted(state: SimState, sim: SimMenu) -> None:
    sim.deleted = True
    for child in state.menu.values():
        if child.parent == sim.label and not child.deleted:
            _mark_menu_deleted(state, child)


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
    "delete_collection": _delete_collection,
    "add_field": _add_field,
    "update_field": _update_field,
    "remove_field": _remove_field,
    "set_view": _set_view,
    "upsert_menu_item": _upsert_menu_item,
    "delete_menu_item": _delete_menu_item,
    "set_permission": _set_permission,
}


# --- diff and warnings -----------------------------------------------


def compute_diff(state: SimState) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for slug, sim in state.collections.items():
        original = state.original_collections.get(slug)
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

    active_menu = {label: item for label, item in state.menu.items() if not item.deleted}
    for label, sim in state.menu.items():
        original = state.original_menu.get(label)
        if sim.deleted:
            if original is not None:
                changes.append(
                    {
                        "kind": "menu.delete",
                        "menu": label,
                        "before": original.payload(),
                        "destructive": False,
                    },
                )
            continue
        if label not in active_menu:
            continue
        if original is None:
            changes.append(
                {
                    "kind": "menu.upsert",
                    "menu": label,
                    "after": sim.payload(),
                    "destructive": False,
                },
            )
        elif original.payload() != sim.payload():
            changes.append(
                {
                    "kind": "menu.update",
                    "menu": label,
                    "before": original.payload(),
                    "after": sim.payload(),
                    "destructive": False,
                },
            )
    for label, original in state.original_menu.items():
        if label not in state.menu and not original.deleted:
            changes.append(
                {
                    "kind": "menu.delete",
                    "menu": label,
                    "before": original.payload(),
                    "destructive": False,
                },
            )

    active_permissions = {
        key: value for key, value in state.permissions.items() if not value.deleted
    }
    for key, sim in active_permissions.items():
        original = state.original_permissions.get(key)
        if original is None:
            changes.append(
                {
                    "kind": "permission.set",
                    "permission": sim.payload(),
                    "destructive": False,
                },
            )
        elif original.payload() != sim.payload():
            changes.append(
                {
                    "kind": "permission.set",
                    "permission": sim.payload(),
                    "before": original.payload(),
                    "destructive": False,
                },
            )
    for key, original in state.original_permissions.items():
        if key not in active_permissions:
            changes.append(
                {
                    "kind": "permission.revoke",
                    "permission": original.payload(),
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


def count_records_with_values(session: Session, collection_id: int | None, key: str) -> int:
    if collection_id is None:
        return 0
    total = 0
    rows = session.execute(
        select(Record.data).where(Record.collection_id == collection_id),
    ).scalars()
    for data in rows:
        value = (data or {}).get(key)
        if value not in (None, "", [], {}):
            total += 1
    return total


def count_records(session: Session, collection_id: int | None) -> int:
    if collection_id is None:
        return 0
    return int(
        session.scalar(
            select(func.count()).select_from(Record).where(Record.collection_id == collection_id),
        )
        or 0,
    )


def compute_warnings(
    session: Session,
    ctx: AppContext,
    state: SimState,
    changes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    for change in changes:
        if change["kind"] == "field.remove":
            collection = state.original_collections.get(change["collection"])
            count = count_records_with_values(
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
                        f"записей с непустыми значениями: {count}"
                    ),
                },
            )
        elif change["kind"] == "field.type_change":
            collection = state.original_collections.get(change["collection"])
            count = count_records_with_values(
                session,
                collection.collection_id if collection else None,
                change["field"],
            )
            migration = ctx.registry.resolve_migration(
                change["before"]["type"],
                change["after"]["type"],
            )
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
                    "message": (
                        f"Тип поля «{change['field']}» меняется с "
                        f"«{change['before']['type']}» на «{change['after']['type']}»"
                        + (
                            "; значения будут мигрированы модулем поля"
                            if migration is not None
                            else f"; значения ({count}) будут сброшены"
                        )
                    ),
                },
            )
        elif change["kind"] == "collection.delete":
            collection = state.original_collections.get(change["collection"])
            records = count_records(session, collection.collection_id if collection else None)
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
    return warnings
