from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from helpers import Stack, error_code, open_stack

pytestmark = pytest.mark.anyio

VOLATILE_KEYS = {
    "created_at",
    "updated_at",
    "deleted_at",
    "ts",
    "trace_id",
    "expires_at",
    "last_used_at",
    "applied_at",
    "rejected_at",
    "built_at",
}

FIELDS = [
    {"key": "title", "label": "Название", "type": "text", "required": True},
    {"key": "amount", "label": "Сумма", "type": "number"},
]


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _normalize(item)
            for key, item in value.items()
            if key not in VOLATILE_KEYS
        }
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    return value


async def _scenario(stack: Stack) -> dict[str, Any]:
    results: dict[str, Any] = {}
    whoami = await stack.call("whoami")
    results["whoami"] = {
        "actor_type": whoami["actor_type"],
        "actor_id": whoami["actor_id"],
        "is_superadmin": whoami["is_superadmin"],
        "scopes": whoami["scopes"],
        "legacy_key": whoami["legacy_key"],
    }
    created = await stack.call(
        "create_collection",
        {"slug": "deals", "name": "Сделки", "fields": FIELDS},
    )
    results["create_collection"] = {
        "status": created["draft"]["status"],
        "classification": created["preview"]["classification"],
    }
    applied = await stack.call("apply_draft", {"draft_id": created["draft"]["id"]})
    results["apply_draft"] = {
        "applied": applied["applied"],
        "collections": [
            item["slug"] for item in applied["result"]["collections"]
        ],
    }
    collections = await stack.call("list_collections")
    results["list_collections"] = {
        "slugs": [item["slug"] for item in collections["items"]],
        "total": collections["total"],
        "next_cursor": collections["next_cursor"],
    }
    questions = await stack.call("describe_project")
    results["describe_project"] = {
        "version": questions["core"]["version"],
        "collections": [item["slug"] for item in questions["collections"]],
        "active_modules": questions["modules"]["active"],
    }
    first = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка 1", "amount": 100}, "idempotency_key": "k1"},
    )
    repeated = await stack.call(
        "create_record",
        {"slug": "deals", "data": {"title": "Сделка 1", "amount": 100}, "idempotency_key": "k1"},
    )
    conflict_flag, conflict_text = await stack.call_raw(
        "create_record",
        {"slug": "deals", "data": {"title": "Другая", "amount": 1}, "idempotency_key": "k1"},
    )
    results["idempotent_create"] = {
        "first_id": first["id"],
        "repeated_id": repeated["id"],
        "conflict": conflict_flag,
        "conflict_code": error_code(conflict_text) if conflict_flag else None,
        "data": first["data"],
    }
    updated = await stack.call(
        "update_record",
        {"slug": "deals", "record_id": first["id"], "data": {"amount": 250}},
    )
    results["update_record"] = updated["data"]
    bulk_ok = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "A", "amount": 1}, {"title": "B", "amount": 2}],
            "mode": "atomic",
        },
    )
    bulk_partial = await stack.call(
        "bulk_create_records",
        {
            "slug": "deals",
            "records": [{"title": "C", "amount": 3}, {"title": "", "amount": 4}],
            "mode": "partial",
        },
    )
    results["bulk_create"] = {
        "atomic": {
            "total": bulk_ok["total"],
            "succeeded": bulk_ok["succeeded"],
            "failed": bulk_ok["failed"],
            "records": [item["record"]["data"] for item in bulk_ok["results"]],
        },
        "partial": {
            "total": bulk_partial["total"],
            "succeeded": bulk_partial["succeeded"],
            "failed": bulk_partial["failed"],
            "codes": [
                item.get("error", {}).get("code") for item in bulk_partial["results"]
            ],
        },
    }
    collected: list[int] = []
    cursor: str | None = None
    while True:
        arguments: dict[str, Any] = {"slug": "deals", "limit": 2, "sort": "amount"}
        if cursor:
            arguments["cursor"] = cursor
        page = await stack.call("list_records", arguments)
        collected.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    results["list_records"] = {"ids": collected}
    found = await stack.call("search_records", {"query": "сделка"})
    results["search_records"] = {
        "total": found["total"],
        "ids": [item["id"] for item in found["items"]],
        "slugs": [item["slug"] for item in found["collections"]],
    }
    drafts = await stack.call("list_drafts", {"limit": 2})
    results["list_drafts"] = {
        "total": drafts["total"],
        "statuses": [item["status"] for item in drafts["items"]],
        "has_next": drafts["next_cursor"] is not None,
    }
    audit = await stack.call("get_audit_log", {"operation": "record.create", "limit": 3})
    results["audit"] = {
        "total": audit["total"],
        "operations": [item["operation"] for item in audit["items"]],
        "results": [item["result"] for item in audit["items"]],
        "actors": [item["actor_type"] for item in audit["items"]],
    }
    deleted = await stack.call(
        "delete_record",
        {"slug": "deals", "record_id": first["id"], "confirm": True},
    )
    results["delete_record"] = deleted
    navigation = await stack.call("get_navigation")
    results["navigation"] = [section["slug"] for section in navigation["sections"]]
    modules = await stack.call("list_modules")
    results["modules"] = sorted(modules["active"])
    return _normalize(results)


async def _collect(mode: str, tmp_path: Path) -> dict[str, Any]:
    target = tmp_path / mode
    target.mkdir(parents=True, exist_ok=True)
    async with open_stack(target, mode=mode) as stack:
        assert stack.server.service.mode == mode
        return await _scenario(stack)


async def test_http_and_embedded_services_return_same_results(tmp_path: Path) -> None:
    http_result = await _collect("http", tmp_path)
    embedded_result = await _collect("embedded", tmp_path)
    assert embedded_result == http_result
