from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, NoReturn, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..context import AppContext
from ..errors import Forbidden, NotFound, ValidationError
from ..fields.registry import ModuleRegistry
from ..models import Collection, View, utcnow
from ..security import Principal
from . import access, audit, record_indexes
from . import records as records_service

VIEW_KINDS = ("table", "kanban", "calendar", "cards")
VIEW_CONFIG_KEYS = frozenset(
    {"filters", "sort", "columns", "group_by", "date_field", "card_fields"},
)
MAX_VIEW_NAME_LENGTH = 200


class ViewField(Protocol):
    key: str
    type: str
    config: dict[str, Any]


def _owner_key(principal: Principal) -> str:
    return principal.email or principal.actor_id


def can_manage_views(principal: Principal) -> bool:
    if principal.is_superadmin:
        return True
    if principal.scopes is not None:
        return bool(principal.scopes & {"schema:draft", "schema:apply", "admin:*"})
    return False


async def _forbid(
    ctx: AppContext,
    principal: Principal,
    collection: Collection,
    operation: str,
    view_id: int | None,
    reason: str,
) -> NoReturn:
    target = (
        f"collection:{collection.slug}:view:{view_id}"
        if view_id is not None
        else f"collection:{collection.slug}:views"
    )
    await audit.record_failure(
        ctx,
        actor=principal.actor,
        operation=operation,
        target=target,
        reason=reason,
        details={"code": "FORBIDDEN"},
    )
    raise Forbidden(reason, details={"collection": collection.slug, "view_id": view_id})


def _field_error(collection: Collection, key: str, code: str, message: str) -> ValidationError:
    return ValidationError(
        message,
        details={"collection": collection.slug, "field": key, "code": code},
    )


def _widget(registry: ModuleRegistry, field: ViewField) -> str | None:
    schema = registry.ui_schema(field.type, field.config or {})
    widget = schema.get("widget")
    return widget if isinstance(widget, str) else None


def is_groupable(registry: ModuleRegistry, field: ViewField) -> bool:
    if field.type in {"status", "ref"}:
        return True
    return _widget(registry, field) in {"select", "status", "ref"}


def _dateable(registry: ModuleRegistry, field: ViewField) -> bool:
    if record_indexes.is_date_field(registry, field.type):
        return True
    return _widget(registry, field) in {"date", "datetime"}


def _sort_tokens(sort: Any) -> list[str]:
    if isinstance(sort, str):
        return [part.strip() for part in sort.split(",") if part.strip()]
    if isinstance(sort, list):
        tokens: list[str] = []
        for item in sort:
            if not isinstance(item, str):
                raise ValidationError(
                    "Сортировка должна быть строкой или списком полей",
                    details={"sort": sort},
                )
            for part in item.split(","):
                cleaned = part.strip()
                if cleaned:
                    tokens.append(cleaned)
        return tokens
    raise ValidationError(
        "Сортировка должна быть строкой или списком полей",
        details={"sort": sort},
    )


def _sort_text(sort: Any) -> str | None:
    tokens = _sort_tokens(sort)
    return ",".join(tokens) if tokens else None


def _check_visible_key(
    collection: Collection,
    fields_by_key: Mapping[str, ViewField],
    allowed_fields: set[str] | None,
    key: str,
) -> ViewField:
    field = fields_by_key.get(key)
    if field is None:
        raise _field_error(
            collection,
            key,
            "unknown_field",
            f"Поле «{key}» не найдено в коллекции «{collection.slug}»",
        )
    if allowed_fields is not None and key not in allowed_fields:
        raise _field_error(
            collection,
            key,
            "field_forbidden",
            f"Поле «{key}» скрыто правами доступа",
        )
    return field


def _validate_string_list(
    collection: Collection,
    value: Any,
    name: str,
) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValidationError(
            f"Поле конфигурации «{name}» должно быть списком строк",
            details={"field": name, "value": value},
        )
    return list(value)


def validate_view_config(
    session: AsyncSession,
    registry: ModuleRegistry,
    collection: Collection,
    fields: Sequence[ViewField],
    *,
    kind: str,
    config: Any,
    allowed_fields: set[str] | None,
) -> dict[str, Any]:
    if kind not in VIEW_KINDS:
        raise ValidationError(
            f"Неизвестный вид представления «{kind}»",
            details={"kind": kind, "available": list(VIEW_KINDS)},
        )
    if not isinstance(config, Mapping):
        raise ValidationError(
            "Конфигурация представления должна быть JSON-объектом",
            details={"collection": collection.slug},
        )
    unknown = sorted(set(config) - VIEW_CONFIG_KEYS)
    if unknown:
        raise ValidationError(
            "Неизвестные ключи конфигурации представления",
            details={"keys": unknown, "available": sorted(VIEW_CONFIG_KEYS)},
        )
    normalized = dict(config)
    fields_by_key = {field.key: field for field in fields}

    filters = normalized.get("filters")
    if filters is not None:
        filter_value = _validate_string_list(collection, filters, "filters")
        records_service._check_hidden_filter_keys(
            filter_value,
            None,
            {key: field for key, field in fields_by_key.items()},
            allowed_fields,
        )
        for raw_filter in filter_value:
            records_service.validate_filter_expression(
                session,
                registry,
                {key: field for key, field in fields_by_key.items()},
                raw_filter,
            )
        normalized["filters"] = filter_value

    sort = normalized.get("sort")
    if sort is not None:
        sort_text = _sort_text(sort)
        records_service._check_hidden_filter_keys(
            None,
            sort_text,
            {key: field for key, field in fields_by_key.items()},
            allowed_fields,
        )
        records_service.validate_sort_expression(
            session,
            registry,
            {key: field for key, field in fields_by_key.items()},
            sort_text,
        )

    for list_key in ("columns", "card_fields"):
        value = normalized.get(list_key)
        if value is None:
            continue
        keys = _validate_string_list(collection, value, list_key)
        for key in keys:
            _check_visible_key(
                collection,
                fields_by_key,
                allowed_fields,
                key,
            )
        normalized[list_key] = keys

    group_by = normalized.get("group_by")
    if group_by is not None:
        if not isinstance(group_by, str) or not group_by:
            raise ValidationError(
                "Поле group_by должно быть ключом поля",
                details={"group_by": group_by},
            )
        field = _check_visible_key(
            collection,
            fields_by_key,
            allowed_fields,
            group_by,
        )
        if not is_groupable(registry, field):
            raise ValidationError(
                f"Поле «{group_by}» не подходит для группировки",
                details={
                    "collection": collection.slug,
                    "field": group_by,
                    "type": field.type,
                    "code": "not_groupable",
                },
            )
    elif kind == "kanban":
        raise ValidationError(
            "Представлению kanban нужен group_by",
            details={"collection": collection.slug, "kind": kind},
        )

    date_field = normalized.get("date_field")
    if date_field is not None:
        if not isinstance(date_field, str) or not date_field:
            raise ValidationError(
                "Поле date_field должно быть ключом поля",
                details={"date_field": date_field},
            )
        field = _check_visible_key(
            collection,
            fields_by_key,
            allowed_fields,
            date_field,
        )
        if not _dateable(registry, field):
            raise ValidationError(
                f"Поле «{date_field}» не является датой",
                details={
                    "collection": collection.slug,
                    "field": date_field,
                    "type": field.type,
                    "code": "not_date",
                },
            )
    elif kind == "calendar":
        raise ValidationError(
            "Представлению calendar нужен date_field",
            details={"collection": collection.slug, "kind": kind},
        )

    return normalized


def _config_keys(config: Mapping[str, Any]) -> set[str]:
    keys: set[str] = set()
    filters = config.get("filters")
    if isinstance(filters, list):
        for raw in filters:
            if isinstance(raw, str):
                keys.add(raw.split(":", 1)[0])
    sort = config.get("sort")
    if isinstance(sort, str):
        tokens = _sort_tokens(sort)
    elif isinstance(sort, list):
        tokens = [str(item) for item in sort if isinstance(item, str)]
    else:
        tokens = []
    for token in tokens:
        keys.add(token[1:] if token[:1] in {"-", "+"} else token)
    for list_key in ("columns", "card_fields"):
        value = config.get(list_key)
        if isinstance(value, list):
            keys.update(item for item in value if isinstance(item, str))
    for key in ("group_by", "date_field"):
        value = config.get(key)
        if isinstance(value, str):
            keys.add(value)
    return keys


def _config_visible(
    config: Mapping[str, Any],
    fields: Sequence[ViewField],
    allowed_fields: set[str] | None,
) -> bool:
    if allowed_fields is None:
        return True
    field_keys = {field.key for field in fields}
    return not any(
        key in field_keys and key not in allowed_fields
        for key in _config_keys(config)
    )


def serialize_view(view: View, collection: Collection) -> dict[str, Any]:
    return {
        "id": view.id,
        "collection": collection.slug,
        "collection_id": view.collection_id,
        "name": view.name,
        "kind": view.kind,
        "config": view.config or {},
        "owner": view.owner,
        "shared": view.shared,
        "is_default": view.is_default,
        "created_at": view.created_at.isoformat() if view.created_at else None,
        "updated_at": view.updated_at.isoformat() if view.updated_at else None,
    }


def deleted_payload(view: View, collection: Collection) -> dict[str, Any]:
    return {
        "deleted": True,
        "id": view.id,
        "collection": collection.slug,
        "name": view.name,
    }


async def _load_view(
    session: AsyncSession,
    collection: Collection,
    view_id: int,
) -> View:
    view = await session.scalar(
        select(View).where(
            View.id == view_id,
            View.collection_id == collection.id,
        ),
    )
    if view is None:
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    return view


def _accessible(view: View, principal: Principal) -> bool:
    return view.shared or view.owner == _owner_key(principal)


def _check_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValidationError("Укажите название представления", details={"name": name})
    if len(cleaned) > MAX_VIEW_NAME_LENGTH:
        raise ValidationError(
            "Название представления слишком длинное",
            details={"name": name, "max_length": MAX_VIEW_NAME_LENGTH},
        )
    return cleaned


async def _clear_defaults(
    session: AsyncSession,
    collection: Collection,
    owner: str,
    *,
    exclude_id: int | None,
) -> None:
    rows = list(
        (
            await session.scalars(
                select(View).where(
                    View.collection_id == collection.id,
                    View.owner == owner,
                    View.is_default.is_(True),
                ),
            )
        ).all(),
    )
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        row.is_default = False


async def list_views(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
) -> list[View]:
    await access.require_read(session, ctx, principal, collection, operation="view.list")
    owner = _owner_key(principal)
    allowed = await access.allowed_fields(session, principal, collection, write=False)
    rows = list(
        (
            await session.scalars(
                select(View)
                .where(
                    View.collection_id == collection.id,
                    (View.shared.is_(True)) | (View.owner == owner),
                )
                .order_by(View.id),
            )
        ).all(),
    )
    return [
        row
        for row in rows
        if _config_visible(row.config or {}, list(collection.fields), allowed)
    ]


async def get_view(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    view_id: int,
) -> View:
    await access.require_read(session, ctx, principal, collection, operation="view.read")
    view = await _load_view(session, collection, view_id)
    if not _accessible(view, principal):
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    allowed = await access.allowed_fields(session, principal, collection, write=False)
    if not _config_visible(view.config or {}, list(collection.fields), allowed):
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    return view


async def create_view(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    *,
    name: str,
    kind: str,
    config: Mapping[str, Any] | None,
    shared: bool,
    is_default: bool,
) -> View:
    await access.require_read(session, ctx, principal, collection, operation="view.create")
    if shared and not can_manage_views(principal):
        await _forbid(
            ctx,
            principal,
            collection,
            "view.create",
            None,
            "Нет права создавать общие представления",
        )
    cleaned_name = _check_name(name)
    allowed = await access.allowed_fields(session, principal, collection, write=False)
    normalized = validate_view_config(
        session,
        ctx.registry,
        collection,
        list(collection.fields),
        kind=kind,
        config=config or {},
        allowed_fields=allowed,
    )
    view = View(
        collection_id=collection.id,
        name=cleaned_name,
        kind=kind,
        config=normalized,
        owner=_owner_key(principal),
        shared=shared,
        is_default=is_default,
    )
    session.add(view)
    await session.flush()
    if is_default:
        await _clear_defaults(
            session,
            collection,
            view.owner,
            exclude_id=view.id,
        )
    audit.record(
        session,
        actor=principal.actor,
        operation="view.create",
        target=f"collection:{collection.slug}:view:{view.id}",
        details={
            "name": view.name,
            "kind": view.kind,
            "shared": view.shared,
            "is_default": view.is_default,
        },
    )
    await session.commit()
    await session.refresh(view)
    return view


async def update_view(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    view_id: int,
    *,
    name: str | None = None,
    kind: str | None = None,
    config: Mapping[str, Any] | None = None,
    shared: bool | None = None,
    is_default: bool | None = None,
) -> View:
    await access.require_read(session, ctx, principal, collection, operation="view.update")
    view = await _load_view(session, collection, view_id)
    if not _accessible(view, principal):
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    manage = can_manage_views(principal)
    owner = _owner_key(principal)
    if view.owner != owner and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.update",
            view_id,
            "Нет права изменять чужое представление",
        )
    if (view.shared or shared is True) and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.update",
            view_id,
            "Нет права изменять общее представление",
        )
    allowed = await access.allowed_fields(session, principal, collection, write=False)
    effective_kind = kind if kind is not None else view.kind
    effective_config = config if config is not None else (view.config or {})
    normalized = validate_view_config(
        session,
        ctx.registry,
        collection,
        list(collection.fields),
        kind=effective_kind,
        config=effective_config,
        allowed_fields=allowed,
    )
    changed: list[str] = []
    if name is not None:
        cleaned_name = _check_name(name)
        if cleaned_name != view.name:
            view.name = cleaned_name
            changed.append("name")
    if kind is not None and kind != view.kind:
        view.kind = kind
        changed.append("kind")
    if normalized != (view.config or {}):
        view.config = normalized
        changed.append("config")
    if shared is not None and shared != view.shared:
        view.shared = shared
        changed.append("shared")
    if is_default is not None and is_default != view.is_default:
        view.is_default = is_default
        changed.append("is_default")
        if is_default:
            await _clear_defaults(
                session,
                collection,
                view.owner,
                exclude_id=view.id,
            )
    view.updated_at = utcnow()
    audit.record(
        session,
        actor=principal.actor,
        operation="view.update",
        target=f"collection:{collection.slug}:view:{view.id}",
        details={"fields": changed},
    )
    await session.commit()
    await session.refresh(view)
    return view


async def delete_view(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    view_id: int,
) -> View:
    await access.require_read(session, ctx, principal, collection, operation="view.delete")
    view = await _load_view(session, collection, view_id)
    if not _accessible(view, principal):
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    manage = can_manage_views(principal)
    if view.owner != _owner_key(principal) and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.delete",
            view_id,
            "Нет права удалять чужое представление",
        )
    if view.shared and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.delete",
            view_id,
            "Нет права удалять общее представление",
        )
    audit.record(
        session,
        actor=principal.actor,
        operation="view.delete",
        target=f"collection:{collection.slug}:view:{view.id}",
        details={"name": view.name, "kind": view.kind, "shared": view.shared},
    )
    await session.delete(view)
    await session.commit()
    return view


async def set_default_view(
    session: AsyncSession,
    ctx: AppContext,
    collection: Collection,
    principal: Principal,
    view_id: int,
) -> View:
    await access.require_read(
        session,
        ctx,
        principal,
        collection,
        operation="view.default",
    )
    view = await _load_view(session, collection, view_id)
    if not _accessible(view, principal):
        raise NotFound(
            f"Представление {view_id} не найдено в коллекции «{collection.slug}»",
            details={"collection": collection.slug, "view_id": view_id},
        )
    manage = can_manage_views(principal)
    if view.owner != _owner_key(principal) and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.default",
            view_id,
            "Нет права назначать представление по умолчанию",
        )
    if view.shared and not manage:
        await _forbid(
            ctx,
            principal,
            collection,
            "view.default",
            view_id,
            "Нет права менять общее представление",
        )
    view.is_default = True
    view.updated_at = utcnow()
    await _clear_defaults(session, collection, view.owner, exclude_id=view.id)
    audit.record(
        session,
        actor=principal.actor,
        operation="view.default",
        target=f"collection:{collection.slug}:view:{view.id}",
        details={"name": view.name},
    )
    await session.commit()
    await session.refresh(view)
    return view


def _rename_filter_key(raw: str, renames: Mapping[str, str]) -> str:
    key, separator, rest = raw.partition(":")
    if key in renames:
        return f"{renames[key]}{separator}{rest}"
    return raw


def _rename_sort_token(token: str, renames: Mapping[str, str]) -> str:
    prefix = token[:1] if token[:1] in {"-", "+"} else ""
    name = token[len(prefix):]
    mapped = renames.get(name, name)
    return f"{prefix}{mapped}"


def _rename_config_keys(
    config: Mapping[str, Any],
    renames: Mapping[str, str],
) -> dict[str, Any]:
    if not renames:
        return dict(config)
    updated = dict(config)
    filters = updated.get("filters")
    if isinstance(filters, list):
        updated["filters"] = [
            _rename_filter_key(item, renames) if isinstance(item, str) else item
            for item in filters
        ]
    sort = updated.get("sort")
    if isinstance(sort, str):
        updated["sort"] = ",".join(
            _rename_sort_token(token, renames)
            for token in _sort_tokens(sort)
        )
    elif isinstance(sort, list):
        updated["sort"] = [
            _rename_sort_token(token, renames) if isinstance(token, str) else token
            for token in sort
        ]
    for list_key in ("columns", "card_fields"):
        value = updated.get(list_key)
        if isinstance(value, list):
            updated[list_key] = [
                renames.get(item, item) if isinstance(item, str) else item
                for item in value
            ]
    for key in ("group_by", "date_field"):
        value = updated.get(key)
        if isinstance(value, str) and value in renames:
            updated[key] = renames[value]
    return updated


def _sanitize_config(
    registry: ModuleRegistry,
    kind: str,
    config: Mapping[str, Any],
    fields_by_key: Mapping[str, ViewField],
) -> tuple[dict[str, Any], bool]:
    if kind not in VIEW_KINDS:
        return dict(config), True
    sanitized = {key: value for key, value in config.items() if key in VIEW_CONFIG_KEYS}
    invalid = False
    filters = sanitized.get("filters")
    if isinstance(filters, list):
        kept_filters = []
        for raw in filters:
            if not isinstance(raw, str):
                continue
            key = raw.split(":", 1)[0]
            if key in fields_by_key or key in records_service.SYSTEM_SORT_KEYS:
                kept_filters.append(raw)
        sanitized["filters"] = kept_filters
    sort = sanitized.get("sort")
    if isinstance(sort, str):
        tokens = []
        for token in _sort_tokens(sort):
            name = token[1:] if token[:1] in {"-", "+"} else token
            if name in fields_by_key or name in records_service.SYSTEM_SORT_KEYS:
                tokens.append(token)
        if tokens:
            sanitized["sort"] = ",".join(tokens)
        else:
            sanitized.pop("sort", None)
    elif isinstance(sort, list):
        kept_tokens = []
        for item in sort:
            if not isinstance(item, str):
                continue
            name = item[1:] if item[:1] in {"-", "+"} else item
            if name in fields_by_key or name in records_service.SYSTEM_SORT_KEYS:
                kept_tokens.append(item)
        if kept_tokens:
            sanitized["sort"] = kept_tokens
        else:
            sanitized.pop("sort", None)
    for list_key in ("columns", "card_fields"):
        value = sanitized.get(list_key)
        if isinstance(value, list):
            sanitized[list_key] = [
                item for item in value if isinstance(item, str) and item in fields_by_key
            ]
    group_by = sanitized.get("group_by")
    if group_by is not None:
        field = fields_by_key.get(group_by) if isinstance(group_by, str) else None
        if field is None or not is_groupable(registry, field):
            sanitized.pop("group_by", None)
            if kind == "kanban":
                invalid = True
    elif kind == "kanban":
        invalid = True
    date_field = sanitized.get("date_field")
    if date_field is not None:
        field = fields_by_key.get(date_field) if isinstance(date_field, str) else None
        if field is None or not _dateable(registry, field):
            sanitized.pop("date_field", None)
            if kind == "calendar":
                invalid = True
    elif kind == "calendar":
        invalid = True
    return sanitized, invalid


async def reconcile_collection_views(
    session: AsyncSession,
    ctx: AppContext,
    collection_id: int,
    fields: Sequence[ViewField],
) -> None:
    fields_by_key = {field.key: field for field in fields}
    renames: dict[str, str] = {}
    for field in fields:
        renamed_from = getattr(field, "renamed_from", None)
        if isinstance(renamed_from, str) and renamed_from:
            renames[renamed_from] = field.key
    rows = list(
        (
            await session.scalars(
                select(View).where(View.collection_id == collection_id),
            )
        ).all(),
    )
    for view in rows:
        renamed_config = _rename_config_keys(view.config or {}, renames)
        sanitized, invalid = _sanitize_config(
            ctx.registry,
            view.kind,
            renamed_config,
            fields_by_key,
        )
        if invalid:
            await session.delete(view)
            continue
        if sanitized != (view.config or {}):
            view.config = sanitized
            view.updated_at = utcnow()
    await session.flush()


async def delete_collection_views(
    session: AsyncSession,
    collection_id: int,
) -> None:
    rows = list(
        (
            await session.scalars(
                select(View).where(View.collection_id == collection_id),
            )
        ).all(),
    )
    for view in rows:
        await session.delete(view)
    await session.flush()
