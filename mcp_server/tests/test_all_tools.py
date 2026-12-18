from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import pytest
from crm_core.models import AuditLog, utcnow
from crm_domain.task_queue.models import Job
from helpers import Stack
from sqlalchemy import func, select

from crm_mcp.registry import TOOL_SPECS

pytestmark = pytest.mark.anyio

FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


async def _audit_max_id(stack: Stack) -> int:
    async with stack.core_app.state.ctx.session_factory() as session:
        value = await session.scalar(select(func.max(AuditLog.id)))
        return int(value or 0)


async def _audit_entries(stack: Stack, since: int) -> list[AuditLog]:
    async with stack.core_app.state.ctx.session_factory() as session:
        rows = await session.scalars(
            select(AuditLog).where(AuditLog.id > since).order_by(AuditLog.id),
        )
        return list(rows)


async def _expect_audit(stack: Stack, since: int, *operations: str) -> None:
    entries = await _audit_entries(stack, since)
    matched = [
        entry
        for entry in entries
        if entry.actor_type == "agent"
        and entry.result == "success"
        and entry.operation in operations
    ]
    assert matched, [
        (entry.actor_type, entry.operation, entry.result, entry.target)
        for entry in entries
    ]


async def _create_collection(
    stack: Stack,
    *,
    slug: str = "deals",
    fields: list[dict[str, Any]] | None = None,
    menu: bool = False,
) -> None:
    operations: list[dict[str, Any]] = [
        {
            "op": "create_collection",
            "slug": slug,
            "name": "Сделки",
            "fields": fields if fields is not None else FIELDS,
        },
    ]
    if menu:
        operations.append({"op": "upsert_menu_item", "label": "Сделки", "collection": slug})
    draft = await stack.call("create_draft", {"operations": operations})
    await stack.call("apply_draft", {"draft_id": draft["draft"]["id"]})


async def _record(stack: Stack, data: dict[str, Any] | None = None) -> int:
    created = await stack.call(
        "create_record",
        {"slug": "deals", "data": data or {"title": "Сделка", "amount": 10}},
    )
    return int(created["id"])


async def _draft(stack: Stack, operations: list[dict[str, Any]]) -> int:
    created = await stack.call("create_draft", {"operations": operations})
    return int(created["draft"]["id"])


async def _scenario_capabilities(stack: Stack) -> None:
    result = await stack.call("capabilities")
    assert result["mode"] == "http"
    assert "capabilities" in result["available"]


async def _scenario_list_collections(stack: Stack) -> None:
    result = await stack.call("list_collections")
    assert result["items"] == []


async def _scenario_get_collection_schema(stack: Stack) -> None:
    await _create_collection(stack)
    result = await stack.call("get_collection_schema", {"slug": "deals"})
    assert result["slug"] == "deals"


async def _scenario_create_collection(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("create_collection", {"slug": "deals", "name": "Сделки"})
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_update_collection(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_collection",
        {"slug": "deals", "name": "Новое имя"},
    )
    assert result["preview"]["classification"] == "additive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_rename_collection(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "rename_collection",
        {"slug": "deals", "new_slug": "sales"},
    )
    assert result["preview"]["classification"] == "additive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_delete_collection(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call("delete_collection", {"slug": "deals"})
    assert result["preview"]["classification"] == "destructive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_add_field(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "add_field",
        {"slug": "deals", "key": "note", "label": "Заметка", "type": "text"},
    )
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_update_field(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_field",
        {"slug": "deals", "key": "title", "label": "Заголовок"},
    )
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_rename_field(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "rename_field",
        {"slug": "deals", "key": "title", "new_key": "name"},
    )
    assert result["preview"]["classification"] == "additive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_remove_field(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call("remove_field", {"slug": "deals", "key": "amount"})
    assert result["preview"]["classification"] == "destructive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_create_draft(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_draft",
        {"operations": [{"op": "create_collection", "slug": "deals", "name": "Сделки"}]},
    )
    assert result["preview"]["classification"] == "additive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_list_drafts(stack: Stack) -> None:
    await _draft(stack, [{"op": "create_collection", "slug": "deals", "name": "Сделки"}])
    result = await stack.call("list_drafts", {})
    assert result["total"] == 1
    assert result["next_cursor"] is None


async def _scenario_get_draft(stack: Stack) -> None:
    draft_id = await _draft(
        stack,
        [{"op": "create_collection", "slug": "deals", "name": "Сделки"}],
    )
    result = await stack.call("get_draft", {"draft_id": draft_id})
    assert result["id"] == draft_id


async def _scenario_preview_draft(stack: Stack) -> None:
    draft_id = await _draft(
        stack,
        [{"op": "create_collection", "slug": "deals", "name": "Сделки"}],
    )
    result = await stack.call("preview_draft", {"draft_id": draft_id})
    assert result["preview"]["classification"] == "additive"


async def _scenario_edit_draft(stack: Stack) -> None:
    draft_id = await _draft(
        stack,
        [{"op": "create_collection", "slug": "deals", "name": "Сделки"}],
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "edit_draft",
        {"draft_id": draft_id, "note": "правка"},
    )
    assert result["draft"]["note"] == "правка"
    await _expect_audit(stack, since, "draft.update")


async def _scenario_apply_draft(stack: Stack) -> None:
    draft_id = await _draft(
        stack,
        [{"op": "create_collection", "slug": "deals", "name": "Сделки"}],
    )
    since = await _audit_max_id(stack)
    result = await stack.call("apply_draft", {"draft_id": draft_id})
    assert result["applied"] is True
    await _expect_audit(stack, since, "draft.apply")


async def _scenario_reject_draft(stack: Stack) -> None:
    draft_id = await _draft(
        stack,
        [{"op": "create_collection", "slug": "deals", "name": "Сделки"}],
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "reject_draft",
        {"draft_id": draft_id, "reason": "не нужно"},
    )
    assert result["status"] == "rejected"
    await _expect_audit(stack, since, "draft.reject")


async def _scenario_generate_schema_from_text(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call(
        "generate_schema_from_text",
        {"prompt": "Создай коллекцию Сделки: название, сумма"},
    )
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_list_versions(stack: Stack) -> None:
    await _create_collection(stack)
    result = await stack.call("list_versions", {"slug": "deals"})
    assert result["current_version"] == 1
    assert result["items"][0]["version"] == 1


async def _scenario_rollback_collection(stack: Stack) -> None:
    await _create_collection(stack)
    draft = await stack.call(
        "add_field",
        {"slug": "deals", "key": "note", "label": "Заметка", "type": "text"},
    )
    await stack.call("apply_draft", {"draft_id": draft["draft"]["id"]})
    since = await _audit_max_id(stack)
    result = await stack.call("rollback_collection", {"slug": "deals", "version": 1})
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_set_view(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "set_view",
        {"slug": "deals", "view": {"kind": "table"}},
    )
    assert result["preview"]["classification"] == "additive"
    await _expect_audit(stack, since, "draft.create")


async def _scenario_list_views(stack: Stack) -> None:
    await _create_collection(stack)
    result = await stack.call("list_views", {"slug": "deals"})
    assert result["items"] == []
    assert result["total"] == 0


async def _scenario_get_view(stack: Stack) -> None:
    await _create_collection(stack)
    created = await stack.call(
        "create_view",
        {"slug": "deals", "name": "Таблица", "kind": "table", "config": {}},
    )
    result = await stack.call("get_view", {"slug": "deals", "view_id": created["id"]})
    assert result["id"] == created["id"]


async def _scenario_create_view(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_view",
        {"slug": "deals", "name": "Таблица", "kind": "table", "config": {}},
    )
    assert result["name"] == "Таблица"
    await _expect_audit(stack, since, "view.create")


async def _scenario_update_view(stack: Stack) -> None:
    await _create_collection(stack)
    created = await stack.call(
        "create_view",
        {"slug": "deals", "name": "Таблица", "kind": "table", "config": {}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_view",
        {"slug": "deals", "view_id": created["id"], "name": "Новая"},
    )
    assert result["name"] == "Новая"
    await _expect_audit(stack, since, "view.update")


async def _scenario_delete_view(stack: Stack) -> None:
    await _create_collection(stack)
    created = await stack.call(
        "create_view",
        {"slug": "deals", "name": "Таблица", "kind": "table", "config": {}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_view",
        {"slug": "deals", "view_id": created["id"]},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "view.delete")


async def _scenario_get_navigation(stack: Stack) -> None:
    await _create_collection(stack, menu=True)
    result = await stack.call("get_navigation")
    assert result["menu"]


async def _scenario_upsert_menu_item(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "upsert_menu_item",
        {"label": "Сделки", "collection": "deals"},
    )
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_delete_menu_item(stack: Stack) -> None:
    await _create_collection(stack, menu=True)
    since = await _audit_max_id(stack)
    result = await stack.call("delete_menu_item", {"label": "Сделки"})
    assert result["draft"]["id"]
    await _expect_audit(stack, since, "draft.create")


async def _scenario_list_records(stack: Stack) -> None:
    await _create_collection(stack)
    await _record(stack)
    result = await stack.call("list_records", {"slug": "deals"})
    assert result["total"] == 1


async def _scenario_get_record(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    result = await stack.call("get_record", {"slug": "deals", "record_id": record_id})
    assert result["id"] == record_id


async def _scenario_create_record(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка"}},
    )
    assert result["data"]["title"] == "Сделка"
    await _expect_audit(stack, since, "record.create")


async def _scenario_update_record(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_record",
        {"slug": "deals", "record_id": record_id, "data": {"title": "Новая"}},
    )
    assert result["data"]["title"] == "Новая"
    await _expect_audit(stack, since, "record.update")


async def _scenario_delete_record(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "record.delete")


async def _scenario_list_trash(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    result = await stack.call("list_trash", {"slug": "deals"})
    assert result["total"] == 1


async def _scenario_restore_record(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "restore_record",
        {"slug": "deals", "record_id": record_id},
    )
    assert result["id"] == record_id
    await _expect_audit(stack, since, "record.restore")


async def _scenario_purge_record(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "purge_record",
        {"slug": "deals", "record_id": record_id, "confirm": True},
    )
    assert result["purged"] is True
    await _expect_audit(stack, since, "record.purge")


async def _scenario_record_versions(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    result = await stack.call(
        "record_versions",
        {"slug": "deals", "record_id": record_id},
    )
    assert result["current_version"] == 1


async def _scenario_rollback_record_version(stack: Stack) -> None:
    await _create_collection(stack)
    record_id = await _record(stack)
    await stack.call(
        "update_record",
        {"slug": "deals", "record_id": record_id, "data": {"title": "Новая"}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "rollback_record_version",
        {"slug": "deals", "record_id": record_id, "version": 1, "confirm": True},
    )
    assert result["data"]["title"] == "Сделка"
    await _expect_audit(stack, since, "record.rollback")


async def _scenario_aggregate_records(stack: Stack) -> None:
    await _create_collection(stack)
    await _record(stack)
    result = await stack.call(
        "aggregate_records",
        {"slug": "deals", "metrics": ["count", "sum:amount"]},
    )
    assert result["metrics"]["count"] == 1


async def _scenario_search_records(stack: Stack) -> None:
    await _create_collection(stack)
    await _record(stack)
    result = await stack.call("search_records", {"query": "сделка"})
    assert result["total"] == 1


async def _scenario_bulk_create_records(stack: Stack) -> None:
    await _create_collection(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "A"}, {"title": "B"}],
            "mode": "atomic",
        },
    )
    assert result["succeeded"] == 2
    await _expect_audit(stack, since, "record.create")


async def _scenario_bulk_update_records(stack: Stack) -> None:
    await _create_collection(stack)
    first = await _record(stack, {"title": "A"})
    second = await _record(stack, {"title": "B"})
    since = await _audit_max_id(stack)
    result = await stack.call(
        "bulk_update_records",
        {
            "slug": "deals",
            "items": [
                {"id": first, "data": {"title": "A1"}},
                {"id": second, "data": {"title": "B1"}},
            ],
            "mode": "atomic",
        },
    )
    assert result["succeeded"] == 2
    await _expect_audit(stack, since, "record.update")


async def _scenario_bulk_delete_records(stack: Stack) -> None:
    await _create_collection(stack)
    first = await _record(stack, {"title": "A"})
    second = await _record(stack, {"title": "B"})
    since = await _audit_max_id(stack)
    result = await stack.call(
        "bulk_delete_records",
        {"slug": "deals", "record_ids": [first, second], "mode": "atomic"},
    )
    assert result["succeeded"] == 2
    await _expect_audit(stack, since, "record.delete")


async def _scenario_list_migrations(stack: Stack) -> None:
    result = await stack.call("list_migrations", {})
    assert result["total"] == 0


async def _scenario_list_modules(stack: Stack) -> None:
    result = await stack.call("list_modules")
    assert "text" in result["active"]


async def _scenario_rescan_modules(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("rescan_modules", {"confirm": True})
    assert result["rescanned"] >= 1
    await _expect_audit(stack, since, "module.rescan")


async def _scenario_register_module(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("register_module", {"name": "text", "confirm": True})
    assert result["name"] == "text"
    await _expect_audit(stack, since, "module.register")


async def _scenario_trust_module(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("trust_module", {"name": "text", "confirm": True})
    assert result["name"] == "text"
    await _expect_audit(stack, since, "module.trust")


async def _scenario_list_users(stack: Stack) -> None:
    result = await stack.call("list_users")
    assert result["total"] == 1


async def _scenario_create_user(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_user",
        {"email": "user@example.com", "password": "password123"},
    )
    assert result["email"] == "user@example.com"
    await _expect_audit(stack, since, "user.create")


async def _scenario_grant_access(stack: Stack) -> None:
    await _create_collection(stack)
    user = await stack.call(
        "create_user",
        {"email": "user@example.com", "password": "password123"},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "grant_access",
        {"collection": "deals", "user_id": user["id"]},
    )
    assert result["id"] == user["id"]
    assert any(item["slug"] == "deals" for item in result["permissions"])
    await _expect_audit(stack, since, "permission.set")


async def _scenario_revoke_access(stack: Stack) -> None:
    await _create_collection(stack)
    user = await stack.call(
        "create_user",
        {"email": "user@example.com", "password": "password123"},
    )
    await stack.call(
        "grant_access",
        {"collection": "deals", "user_id": user["id"]},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "revoke_access",
        {"collection": "deals", "user_id": user["id"]},
    )
    assert result["revoked"] is True
    await _expect_audit(stack, since, "permission.revoke")


async def _scenario_get_audit_log(stack: Stack) -> None:
    result = await stack.call("get_audit_log", {"limit": 5})
    assert "items" in result


async def _scenario_get_settings(stack: Stack) -> None:
    result = await stack.call("get_settings")
    assert result["auto_mode"] is False


async def _scenario_set_auto_mode(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("set_auto_mode", {"enabled": True})
    assert result["auto_mode"] is True
    await _expect_audit(stack, since, "settings.update")


async def _scenario_backup_list(stack: Stack) -> None:
    result = await stack.call("backup_list")
    assert result["items"] == []


async def _scenario_backup_create(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("backup_create")
    assert result["id"]
    await _expect_audit(stack, since, "backup.create")


async def _scenario_backup_verify(stack: Stack) -> None:
    created = await stack.call("backup_create")
    since = await _audit_max_id(stack)
    result = await stack.call("backup_verify", {"backup_id": created["id"]})
    assert result["ok"] is True
    await _expect_audit(stack, since, "backup.verify")


async def _scenario_backup_restore(stack: Stack) -> None:
    created = await stack.call("backup_create")
    result = await stack.call(
        "backup_restore",
        {"backup_id": created["id"], "confirm": True},
    )
    assert result["id"] == created["id"]
    await _expect_audit(stack, 0, "backup.restore")


async def _scenario_whoami(stack: Stack) -> None:
    result = await stack.call("whoami")
    assert result["actor_type"] == "agent"


async def _scenario_describe_project(stack: Stack) -> None:
    result = await stack.call("describe_project")
    assert result["core"]["version"] == "0.1.0"


async def _scenario_search_docs(stack: Stack) -> None:
    result = await stack.call("search_docs", {"query": "коллекц"})
    assert result["matches"]


async def _scenario_get_catalog(stack: Stack) -> None:
    result = await stack.call("get_catalog")
    assert "catalog" in result


async def _scenario_check_skill_compatibility(stack: Stack) -> None:
    result = await stack.call(
        "check_skill_compatibility",
        {"skill_version": "0.1.0", "core_version": "0.1.0"},
    )
    assert result["compatible"] is True



async def _domain_contact(stack: Stack, **data: Any) -> dict[str, Any]:
    payload = {"name": "Контакт", **data} if data else {"name": "Контакт"}
    return await stack.call("create_contact", {"data": payload})


async def _domain_company(stack: Stack, **data: Any) -> dict[str, Any]:
    payload = {"name": "Компания", **data} if data else {"name": "Компания"}
    return await stack.call("create_company", {"data": payload})


async def _domain_deal(stack: Stack, **data: Any) -> dict[str, Any]:
    payload = {"title": "Сделка", **data} if data else {"title": "Сделка"}
    return await stack.call("create_deal", {"data": payload})


async def _default_pipeline(stack: Stack) -> dict[str, Any]:
    listed = await stack.call("list_pipelines")
    pipeline_id = int(listed["items"][0]["id"])
    return await stack.call("get_pipeline", {"pipeline_id": pipeline_id})


async def _scenario_list_contacts(stack: Stack) -> None:
    await _domain_contact(stack)
    result = await stack.call("list_contacts")
    assert result["total"] == 1


async def _scenario_get_contact(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    result = await stack.call("get_contact", {"contact_id": contact["id"]})
    assert result["id"] == contact["id"]


async def _scenario_create_contact(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await _domain_contact(stack, email="agent@example.com")
    assert result["email"] == "agent@example.com"
    await _expect_audit(stack, since, "crm.contact.create")


async def _scenario_update_contact(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_contact",
        {"contact_id": contact["id"], "data": {"phone": "+79990000000"}},
    )
    assert result["phone"] == "+79990000000"
    await _expect_audit(stack, since, "crm.contact.update")


async def _scenario_delete_contact(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_contact",
        {"contact_id": contact["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.contact.delete")


async def _scenario_restore_contact(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    await stack.call("delete_contact", {"contact_id": contact["id"], "confirm": True})
    since = await _audit_max_id(stack)
    result = await stack.call("restore_contact", {"contact_id": contact["id"]})
    assert result["deleted_at"] is None
    await _expect_audit(stack, since, "crm.contact.restore")


async def _scenario_list_companies(stack: Stack) -> None:
    await _domain_company(stack)
    result = await stack.call("list_companies")
    assert result["total"] == 1


async def _scenario_get_company(stack: Stack) -> None:
    company = await _domain_company(stack)
    result = await stack.call("get_company", {"company_id": company["id"]})
    assert result["id"] == company["id"]


async def _scenario_create_company(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await _domain_company(stack, domain="example.com")
    assert result["domain"] == "example.com"
    await _expect_audit(stack, since, "crm.company.create")


async def _scenario_update_company(stack: Stack) -> None:
    company = await _domain_company(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_company",
        {"company_id": company["id"], "data": {"phone": "+74950000000"}},
    )
    assert result["phone"] == "+74950000000"
    await _expect_audit(stack, since, "crm.company.update")


async def _scenario_delete_company(stack: Stack) -> None:
    company = await _domain_company(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_company",
        {"company_id": company["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.company.delete")


async def _scenario_restore_company(stack: Stack) -> None:
    company = await _domain_company(stack)
    await stack.call("delete_company", {"company_id": company["id"], "confirm": True})
    since = await _audit_max_id(stack)
    result = await stack.call("restore_company", {"company_id": company["id"]})
    assert result["deleted_at"] is None
    await _expect_audit(stack, since, "crm.company.restore")


async def _scenario_list_pipelines(stack: Stack) -> None:
    result = await stack.call("list_pipelines")
    assert result["total"] >= 1
    assert result["items"][0]["is_default"] is True


async def _scenario_get_pipeline(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    assert pipeline["stages"]


async def _scenario_create_pipeline(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_pipeline",
        {
            "data": {
                "name": "Тестовая воронка",
                "stages": [{"name": "Старт", "kind": "open", "probability": 10}],
            },
        },
    )
    assert result["name"] == "Тестовая воронка"
    await _expect_audit(stack, since, "crm.pipeline.create")


async def _scenario_update_pipeline(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_pipeline",
        {"pipeline_id": pipeline["id"], "data": {"name": "Основная воронка 2"}},
    )
    assert result["name"] == "Основная воронка 2"
    await _expect_audit(stack, since, "crm.pipeline.update")


async def _scenario_delete_pipeline(stack: Stack) -> None:
    created = await stack.call(
        "create_pipeline",
        {"data": {"name": "Удаляемая", "stages": [{"name": "Старт"}]}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_pipeline",
        {"pipeline_id": created["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.pipeline.delete")


async def _scenario_create_pipeline_stage(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_pipeline_stage",
        {
            "pipeline_id": pipeline["id"],
            "data": {"name": "Новая стадия", "kind": "open", "probability": 30, "order": 10},
        },
    )
    assert result["name"] == "Новая стадия"
    await _expect_audit(stack, since, "crm.stage.create")


async def _scenario_update_pipeline_stage(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    stage = await stack.call(
        "create_pipeline_stage",
        {"pipeline_id": pipeline["id"], "data": {"name": "Стадия", "order": 10}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_pipeline_stage",
        {
            "pipeline_id": pipeline["id"],
            "stage_id": stage["id"],
            "data": {"name": "Стадия 2", "probability": 40},
        },
    )
    assert result["name"] == "Стадия 2"
    await _expect_audit(stack, since, "crm.stage.update")


async def _scenario_delete_pipeline_stage(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    stage = await stack.call(
        "create_pipeline_stage",
        {"pipeline_id": pipeline["id"], "data": {"name": "Лишняя", "order": 11}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_pipeline_stage",
        {"pipeline_id": pipeline["id"], "stage_id": stage["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.stage.delete")


async def _scenario_list_deals(stack: Stack) -> None:
    await _domain_deal(stack)
    result = await stack.call("list_deals")
    assert result["total"] == 1


async def _scenario_get_deal(stack: Stack) -> None:
    deal = await _domain_deal(stack)
    result = await stack.call("get_deal", {"deal_id": deal["id"]})
    assert result["id"] == deal["id"]


async def _scenario_create_deal(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await _domain_deal(stack, amount_minor=12345, currency="RUB")
    assert result["amount_minor"] == 12345
    await _expect_audit(stack, since, "crm.deal.create")


async def _scenario_update_deal(stack: Stack) -> None:
    deal = await _domain_deal(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_deal",
        {"deal_id": deal["id"], "data": {"amount_minor": 999}},
    )
    assert result["amount_minor"] == 999
    await _expect_audit(stack, since, "crm.deal.update")


async def _scenario_delete_deal(stack: Stack) -> None:
    deal = await _domain_deal(stack)
    since = await _audit_max_id(stack)
    result = await stack.call("delete_deal", {"deal_id": deal["id"], "confirm": True})
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.deal.delete")


async def _scenario_restore_deal(stack: Stack) -> None:
    deal = await _domain_deal(stack)
    await stack.call("delete_deal", {"deal_id": deal["id"], "confirm": True})
    since = await _audit_max_id(stack)
    result = await stack.call("restore_deal", {"deal_id": deal["id"]})
    assert result["deleted_at"] is None
    await _expect_audit(stack, since, "crm.deal.restore")


async def _scenario_change_deal_stage(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    deal = await _domain_deal(stack, pipeline_id=pipeline["id"])
    since = await _audit_max_id(stack)
    result = await stack.call(
        "change_deal_stage",
        {"deal_id": deal["id"], "stage_id": pipeline["stages"][1]["id"]},
    )
    assert result["stage_id"] == pipeline["stages"][1]["id"]
    await _expect_audit(stack, since, "crm.deal.stage_change")


async def _scenario_deal_stage_history(stack: Stack) -> None:
    pipeline = await _default_pipeline(stack)
    deal = await _domain_deal(stack, pipeline_id=pipeline["id"])
    await stack.call(
        "change_deal_stage",
        {"deal_id": deal["id"], "stage_id": pipeline["stages"][1]["id"]},
    )
    result = await stack.call("deal_stage_history", {"deal_id": deal["id"]})
    assert result["total"] == 2
    assert result["items"][0]["to_stage_name"] == "В работе"


async def _scenario_aggregate_deals(stack: Stack) -> None:
    await _domain_deal(stack, amount_minor=500)
    result = await stack.call("aggregate_deals")
    assert result["count"] == 1
    assert result["amount_minor"] == 500


async def _scenario_list_tasks(stack: Stack) -> None:
    await stack.call("create_task", {"data": {"title": "Задача", "assignee": "agent"}})
    result = await stack.call("list_tasks", {"view": "mine"})
    assert result["total"] == 1


async def _scenario_get_task(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    result = await stack.call("get_task", {"task_id": task["id"]})
    assert result["id"] == task["id"]


async def _scenario_create_task(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await stack.call("create_task", {"data": {"title": "Позвонить"}})
    assert result["title"] == "Позвонить"
    await _expect_audit(stack, since, "crm.task.create")


async def _scenario_update_task(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_task",
        {"task_id": task["id"], "data": {"status": "done"}},
    )
    assert result["status"] == "done"
    await _expect_audit(stack, since, "crm.task.update")


async def _scenario_delete_task(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    since = await _audit_max_id(stack)
    result = await stack.call("delete_task", {"task_id": task["id"], "confirm": True})
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.task.delete")


async def _scenario_restore_task(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    await stack.call("delete_task", {"task_id": task["id"], "confirm": True})
    since = await _audit_max_id(stack)
    result = await stack.call("restore_task", {"task_id": task["id"]})
    assert result["deleted_at"] is None
    await _expect_audit(stack, since, "crm.task.restore")


async def _scenario_list_reminders(stack: Stack) -> None:
    remind_at = (utcnow() + timedelta(days=1)).isoformat()
    await stack.call(
        "create_task",
        {"data": {"title": "Задача", "remind_at": remind_at}},
    )
    result = await stack.call("list_reminders")
    assert result["total"] == 1


async def _scenario_create_reminder(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    remind_at = (utcnow() + timedelta(days=1)).isoformat()
    since = await _audit_max_id(stack)
    result = await stack.call(
        "create_reminder",
        {"data": {"task_id": task["id"], "remind_at": remind_at}},
    )
    assert result["status"] == "pending"
    await _expect_audit(stack, since, "crm.reminder.create")


async def _scenario_delete_reminder(stack: Stack) -> None:
    task = await stack.call("create_task", {"data": {"title": "Задача"}})
    remind_at = (utcnow() + timedelta(days=1)).isoformat()
    reminder = await stack.call(
        "create_reminder",
        {"data": {"task_id": task["id"], "remind_at": remind_at}},
    )
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_reminder",
        {"reminder_id": reminder["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.reminder.delete")


async def _scenario_list_timeline(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    result = await stack.call(
        "list_timeline",
        {"entity_type": "contact", "entity_id": contact["id"]},
    )
    assert result["total"] >= 1
    assert result["items"][0]["data"]["event"] == "contact.created"


async def _scenario_add_activity(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "add_activity",
        {
            "entity_type": "contact",
            "entity_id": contact["id"],
            "data": {"kind": "call", "title": "Звонок", "body": "Текст"},
        },
    )
    assert result["kind"] == "call"
    await _expect_audit(stack, since, "crm.activity.create")


async def _scenario_list_comments(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    await stack.call(
        "add_comment",
        {"entity_type": "contact", "entity_id": contact["id"], "data": {"body": "Комментарий"}},
    )
    result = await stack.call(
        "list_comments",
        {"entity_type": "contact", "entity_id": contact["id"]},
    )
    assert result["total"] == 1


async def _scenario_add_comment(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "add_comment",
        {
            "entity_type": "contact",
            "entity_id": contact["id"],
            "data": {"body": "Привет @admin"},
        },
    )
    assert result["body"] == "Привет @admin"
    assert result["mentions"][0]["identifier"] == "admin"
    await _expect_audit(stack, since, "crm.comment.create")


async def _scenario_list_notifications(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    await stack.call(
        "add_comment",
        {
            "entity_type": "contact",
            "entity_id": contact["id"],
            "data": {"body": "Привет @admin"},
        },
    )
    result = await stack.call("list_notifications", {"recipient": "*"})
    assert result["total"] >= 1


async def _scenario_mark_notification_read(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    await stack.call(
        "add_comment",
        {
            "entity_type": "contact",
            "entity_id": contact["id"],
            "data": {"body": "Привет @admin"},
        },
    )
    listed = await stack.call("list_notifications", {"recipient": "*"})
    notification = listed["items"][0]
    since = await _audit_max_id(stack)
    result = await stack.call(
        "mark_notification_read",
        {"notification_id": notification["id"]},
    )
    assert result["read_at"] is not None
    await _expect_audit(stack, since, "crm.notification.read")


async def _scenario_list_jobs(stack: Stack) -> None:
    result = await stack.call("list_jobs")
    assert "stats" in result
    assert "dead_letter" in result


async def _scenario_retry_job(stack: Stack) -> None:
    ctx = stack.core_app.state.ctx
    async with ctx.session_factory() as session:
        job = Job(
            kind="crm.task.reminder",
            payload={"reminder_id": 999999},
            status="dead",
            attempts=3,
            max_attempts=3,
            run_at=utcnow(),
            last_error="сбой",
        )
        session.add(job)
        await session.flush()
        job_id = int(job.id)
        await session.commit()
    since = await _audit_max_id(stack)
    result = await stack.call("retry_job", {"job_id": job_id})
    assert result["status"] == "queued"
    assert result["attempts"] == 0
    await _expect_audit(stack, since, "job.retry")


async def _attachment_upload(stack: Stack, contact_id: int) -> dict[str, Any]:
    import base64

    return await stack.call(
        "upload_attachment",
        {
            "entity_type": "contact",
            "entity_id": contact_id,
            "filename": "note.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(b"hello").decode("ascii"),
        },
    )


async def _scenario_upload_attachment(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    since = await _audit_max_id(stack)
    result = await _attachment_upload(stack, contact["id"])
    assert result["filename"] == "note.txt"
    await _expect_audit(stack, since, "crm.attachment.create")


async def _scenario_list_attachments(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    await _attachment_upload(stack, contact["id"])
    result = await stack.call(
        "list_attachments",
        {"entity_type": "contact", "entity_id": contact["id"]},
    )
    assert result["total"] == 1


async def _scenario_delete_attachment(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    attachment = await _attachment_upload(stack, contact["id"])
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_attachment",
        {"attachment_id": attachment["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.attachment.delete")


async def _scenario_create_attachment_download_link(stack: Stack) -> None:
    contact = await _domain_contact(stack)
    attachment = await _attachment_upload(stack, contact["id"])
    result = await stack.call(
        "create_attachment_download_link",
        {"attachment_id": attachment["id"]},
    )
    assert result["token"]
    assert result["expires_at"]


async def _scenario_import_start(stack: Stack) -> None:
    import base64

    content = "name,email\nАнна,anna@example.com\n".encode()
    since = await _audit_max_id(stack)
    result = await stack.call(
        "import_start",
        {
            "entity_type": "contact",
            "filename": "contacts.csv",
            "content_base64": base64.b64encode(content).decode("ascii"),
            "mapping": {"name": "name", "email": "email"},
        },
    )
    assert result["created_rows"] == 1
    await _expect_audit(stack, since, "crm.import.start")


async def _scenario_import_status(stack: Stack) -> None:
    import base64

    content = "name,email\nАнна,anna@example.com\n".encode()
    started = await stack.call(
        "import_start",
        {
            "entity_type": "contact",
            "filename": "contacts.csv",
            "content_base64": base64.b64encode(content).decode("ascii"),
            "mapping": {"name": "name", "email": "email"},
        },
    )
    result = await stack.call("import_status", {"import_id": started["id"]})
    assert result["status"] == "completed"


async def _scenario_export(stack: Stack) -> None:
    await _domain_contact(stack, email="export@example.com")
    since = await _audit_max_id(stack)
    result = await stack.call(
        "export",
        {"entity_type": "contact", "format": "csv"},
    )
    assert result["content_base64"]
    await _expect_audit(stack, since, "crm.export")


async def _scenario_find_duplicates(stack: Stack) -> None:
    first = await _domain_contact(stack, phone="+79990000001")
    second = await _domain_contact(stack, name="Другой", phone="+79990000001")
    result = await stack.call("find_duplicates", {"entity_type": "contact"})
    assert result["total"] == 1
    assert {item["id"] for item in result["groups"][0]["items"]} == {first["id"], second["id"]}


async def _scenario_merge_duplicates(stack: Stack) -> None:
    first = await _domain_contact(stack, email="merge1@example.com")
    second = await _domain_contact(stack, email="merge2@example.com", phone="+79990000009")
    since = await _audit_max_id(stack)
    result = await stack.call(
        "merge_duplicates",
        {
            "entity_type": "contact",
            "primary_id": first["id"],
            "duplicate_id": second["id"],
            "confirm": True,
        },
    )
    assert result["duplicate"]["merged_into_id"] == first["id"]
    await _expect_audit(stack, since, "crm.contact.merge")


async def _scenario_list_merges(stack: Stack) -> None:
    first = await _domain_contact(stack, email="merge3@example.com")
    second = await _domain_contact(stack, email="merge4@example.com")
    await stack.call(
        "merge_duplicates",
        {
            "entity_type": "contact",
            "primary_id": first["id"],
            "duplicate_id": second["id"],
            "confirm": True,
        },
    )
    result = await stack.call("list_merges", {"entity_type": "contact"})
    assert result["total"] == 1


async def _create_webhook_tool(stack: Stack, **extra: Any) -> dict[str, Any]:
    stack.core_app.state.ctx.settings.webhook_allow_private = True
    payload = {
        "name": "Hooks",
        "url": "http://127.0.0.1/hook",
        "events": ["contact.created"],
        **extra,
    }
    return await stack.call("create_webhook", {"data": payload})


async def _scenario_list_webhooks(stack: Stack) -> None:
    await _create_webhook_tool(stack)
    result = await stack.call("list_webhooks")
    assert result["total"] == 1


async def _scenario_get_webhook(stack: Stack) -> None:
    created = await _create_webhook_tool(stack)
    result = await stack.call("get_webhook", {"webhook_id": created["id"]})
    assert result["id"] == created["id"]
    assert "secret" not in result


async def _scenario_create_webhook(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await _create_webhook_tool(stack)
    assert result["secret"]
    await _expect_audit(stack, since, "crm.webhook.create")


async def _scenario_update_webhook(stack: Stack) -> None:
    created = await _create_webhook_tool(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_webhook",
        {"webhook_id": created["id"], "data": {"enabled": False}},
    )
    assert result["enabled"] is False
    await _expect_audit(stack, since, "crm.webhook.update")


async def _scenario_delete_webhook(stack: Stack) -> None:
    created = await _create_webhook_tool(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_webhook",
        {"webhook_id": created["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.webhook.delete")


async def _scenario_list_webhook_deliveries(stack: Stack) -> None:
    await _create_webhook_tool(stack)
    await _domain_contact(stack)
    result = await stack.call("list_webhook_deliveries")
    assert result["total"] >= 1


async def _scenario_retry_webhook_delivery(stack: Stack) -> None:
    from crm_domain.webhooks.models import WebhookDelivery

    ctx = stack.core_app.state.ctx
    async with ctx.session_factory() as session:
        delivery = WebhookDelivery(
            url="http://127.0.0.1/hook",
            status="failed",
            attempts=1,
            last_error="сбой",
        )
        session.add(delivery)
        await session.flush()
        delivery_id = int(delivery.id)
        await session.commit()
    since = await _audit_max_id(stack)
    result = await stack.call(
        "retry_webhook_delivery",
        {"delivery_id": delivery_id},
    )
    assert result["status"] == "pending"
    await _expect_audit(stack, since, "crm.webhook.delivery.retry")


async def _create_automation_tool(stack: Stack, **extra: Any) -> dict[str, Any]:
    payload = {
        "name": "Правило",
        "trigger_event": "contact.created",
        "conditions": {},
        "actions": [
            {
                "type": "notify_user",
                "recipient": "admin@example.com",
                "title": "Новый контакт",
            }
        ],
        **extra,
    }
    return await stack.call("create_automation", {"data": payload})


async def _scenario_list_automations(stack: Stack) -> None:
    await _create_automation_tool(stack)
    result = await stack.call("list_automations")
    assert result["total"] == 1


async def _scenario_get_automation(stack: Stack) -> None:
    created = await _create_automation_tool(stack)
    result = await stack.call("get_automation", {"automation_id": created["id"]})
    assert result["id"] == created["id"]


async def _scenario_create_automation(stack: Stack) -> None:
    since = await _audit_max_id(stack)
    result = await _create_automation_tool(stack)
    assert result["name"] == "Правило"
    await _expect_audit(stack, since, "crm.automation.create")


async def _scenario_update_automation(stack: Stack) -> None:
    created = await _create_automation_tool(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "update_automation",
        {"automation_id": created["id"], "data": {"name": "Новое правило"}},
    )
    assert result["name"] == "Новое правило"
    await _expect_audit(stack, since, "crm.automation.update")


async def _scenario_delete_automation(stack: Stack) -> None:
    created = await _create_automation_tool(stack)
    since = await _audit_max_id(stack)
    result = await stack.call(
        "delete_automation",
        {"automation_id": created["id"], "confirm": True},
    )
    assert result["deleted"] is True
    await _expect_audit(stack, since, "crm.automation.delete")


async def _scenario_list_automation_runs(stack: Stack) -> None:
    created = await _create_automation_tool(stack)
    result = await stack.call(
        "list_automation_runs",
        {"automation_id": created["id"]},
    )
    assert result["total"] == 0


async def _scenario_report_funnel(stack: Stack) -> None:
    pip = await _default_pipeline(stack)
    result = await stack.call("report_funnel", {"pipeline_id": pip["id"]})
    assert result["pipeline_id"] == pip["id"]
    assert "stages" in result


async def _scenario_report_conversion(stack: Stack) -> None:
    await _domain_deal(stack, amount_minor=1000)
    result = await stack.call("report_conversion", {"bucket": "month"})
    assert result["total"]["created"] == 1


async def _scenario_report_revenue(stack: Stack) -> None:
    result = await stack.call("report_revenue", {"bucket": "month"})
    assert "items" in result
    assert "totals" in result


async def _scenario_report_managers(stack: Stack) -> None:
    await _domain_deal(stack, amount_minor=1000)
    result = await stack.call("report_managers")
    assert result["total"] >= 1


async def _scenario_report_overdue_tasks(stack: Stack) -> None:
    result = await stack.call("report_overdue_tasks")
    assert "total" in result
    assert "items" in result


SCENARIOS: dict[str, Callable[[Stack], Awaitable[None]]] = {
    "list_contacts": _scenario_list_contacts,
    "get_contact": _scenario_get_contact,
    "create_contact": _scenario_create_contact,
    "update_contact": _scenario_update_contact,
    "delete_contact": _scenario_delete_contact,
    "restore_contact": _scenario_restore_contact,
    "list_companies": _scenario_list_companies,
    "get_company": _scenario_get_company,
    "create_company": _scenario_create_company,
    "update_company": _scenario_update_company,
    "delete_company": _scenario_delete_company,
    "restore_company": _scenario_restore_company,
    "list_pipelines": _scenario_list_pipelines,
    "get_pipeline": _scenario_get_pipeline,
    "create_pipeline": _scenario_create_pipeline,
    "update_pipeline": _scenario_update_pipeline,
    "delete_pipeline": _scenario_delete_pipeline,
    "create_pipeline_stage": _scenario_create_pipeline_stage,
    "update_pipeline_stage": _scenario_update_pipeline_stage,
    "delete_pipeline_stage": _scenario_delete_pipeline_stage,
    "list_deals": _scenario_list_deals,
    "get_deal": _scenario_get_deal,
    "create_deal": _scenario_create_deal,
    "update_deal": _scenario_update_deal,
    "delete_deal": _scenario_delete_deal,
    "restore_deal": _scenario_restore_deal,
    "change_deal_stage": _scenario_change_deal_stage,
    "deal_stage_history": _scenario_deal_stage_history,
    "aggregate_deals": _scenario_aggregate_deals,
    "list_tasks": _scenario_list_tasks,
    "get_task": _scenario_get_task,
    "create_task": _scenario_create_task,
    "update_task": _scenario_update_task,
    "delete_task": _scenario_delete_task,
    "restore_task": _scenario_restore_task,
    "list_reminders": _scenario_list_reminders,
    "create_reminder": _scenario_create_reminder,
    "delete_reminder": _scenario_delete_reminder,
    "list_timeline": _scenario_list_timeline,
    "add_activity": _scenario_add_activity,
    "list_comments": _scenario_list_comments,
    "add_comment": _scenario_add_comment,
    "list_notifications": _scenario_list_notifications,
    "mark_notification_read": _scenario_mark_notification_read,
    "upload_attachment": _scenario_upload_attachment,
    "list_attachments": _scenario_list_attachments,
    "delete_attachment": _scenario_delete_attachment,
    "create_attachment_download_link": _scenario_create_attachment_download_link,
    "import_start": _scenario_import_start,
    "import_status": _scenario_import_status,
    "export": _scenario_export,
    "find_duplicates": _scenario_find_duplicates,
    "merge_duplicates": _scenario_merge_duplicates,
    "list_merges": _scenario_list_merges,
    "list_webhooks": _scenario_list_webhooks,
    "get_webhook": _scenario_get_webhook,
    "create_webhook": _scenario_create_webhook,
    "update_webhook": _scenario_update_webhook,
    "delete_webhook": _scenario_delete_webhook,
    "list_webhook_deliveries": _scenario_list_webhook_deliveries,
    "retry_webhook_delivery": _scenario_retry_webhook_delivery,
    "list_automations": _scenario_list_automations,
    "get_automation": _scenario_get_automation,
    "create_automation": _scenario_create_automation,
    "update_automation": _scenario_update_automation,
    "delete_automation": _scenario_delete_automation,
    "list_automation_runs": _scenario_list_automation_runs,
    "report_funnel": _scenario_report_funnel,
    "report_conversion": _scenario_report_conversion,
    "report_revenue": _scenario_report_revenue,
    "report_managers": _scenario_report_managers,
    "report_overdue_tasks": _scenario_report_overdue_tasks,
    "list_jobs": _scenario_list_jobs,
    "retry_job": _scenario_retry_job,
    "capabilities": _scenario_capabilities,
    "list_collections": _scenario_list_collections,
    "get_collection_schema": _scenario_get_collection_schema,
    "create_collection": _scenario_create_collection,
    "update_collection": _scenario_update_collection,
    "rename_collection": _scenario_rename_collection,
    "delete_collection": _scenario_delete_collection,
    "add_field": _scenario_add_field,
    "update_field": _scenario_update_field,
    "rename_field": _scenario_rename_field,
    "remove_field": _scenario_remove_field,
    "create_draft": _scenario_create_draft,
    "list_drafts": _scenario_list_drafts,
    "get_draft": _scenario_get_draft,
    "preview_draft": _scenario_preview_draft,
    "edit_draft": _scenario_edit_draft,
    "apply_draft": _scenario_apply_draft,
    "reject_draft": _scenario_reject_draft,
    "generate_schema_from_text": _scenario_generate_schema_from_text,
    "list_versions": _scenario_list_versions,
    "rollback_collection": _scenario_rollback_collection,
    "set_view": _scenario_set_view,
    "list_views": _scenario_list_views,
    "get_view": _scenario_get_view,
    "create_view": _scenario_create_view,
    "update_view": _scenario_update_view,
    "delete_view": _scenario_delete_view,
    "get_navigation": _scenario_get_navigation,
    "upsert_menu_item": _scenario_upsert_menu_item,
    "delete_menu_item": _scenario_delete_menu_item,
    "list_records": _scenario_list_records,
    "get_record": _scenario_get_record,
    "create_record": _scenario_create_record,
    "update_record": _scenario_update_record,
    "delete_record": _scenario_delete_record,
    "list_trash": _scenario_list_trash,
    "restore_record": _scenario_restore_record,
    "purge_record": _scenario_purge_record,
    "record_versions": _scenario_record_versions,
    "rollback_record_version": _scenario_rollback_record_version,
    "aggregate_records": _scenario_aggregate_records,
    "search_records": _scenario_search_records,
    "bulk_create_records": _scenario_bulk_create_records,
    "bulk_update_records": _scenario_bulk_update_records,
    "bulk_delete_records": _scenario_bulk_delete_records,
    "list_migrations": _scenario_list_migrations,
    "list_modules": _scenario_list_modules,
    "rescan_modules": _scenario_rescan_modules,
    "register_module": _scenario_register_module,
    "trust_module": _scenario_trust_module,
    "list_users": _scenario_list_users,
    "create_user": _scenario_create_user,
    "grant_access": _scenario_grant_access,
    "revoke_access": _scenario_revoke_access,
    "get_audit_log": _scenario_get_audit_log,
    "get_settings": _scenario_get_settings,
    "set_auto_mode": _scenario_set_auto_mode,
    "backup_list": _scenario_backup_list,
    "backup_create": _scenario_backup_create,
    "backup_verify": _scenario_backup_verify,
    "backup_restore": _scenario_backup_restore,
    "whoami": _scenario_whoami,
    "describe_project": _scenario_describe_project,
    "search_docs": _scenario_search_docs,
    "get_catalog": _scenario_get_catalog,
    "check_skill_compatibility": _scenario_check_skill_compatibility,
}


@pytest.mark.parametrize("tool_name", [spec.name for spec in TOOL_SPECS])
async def test_every_registered_tool_has_call_scenario(stack, tool_name) -> None:
    scenario = SCENARIOS.get(tool_name)
    if scenario is None:
        pytest.fail(f"Нет сценария tools/call для инструмента {tool_name}")
    assert tool_name in {tool.name for tool in (await stack.session.list_tools()).tools}
    await scenario(stack)
