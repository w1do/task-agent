from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crm_core.config import Settings
from crm_core.db import create_schema
from crm_core.main import create_app
from crm_core.modules_registry import ModuleRegistry
from crm_core.services import modules as modules_service

ROOT = Path(__file__).resolve().parents[2]
FIELD_MODULES_DIR = ROOT / "field_modules"

SUPERADMIN_EMAIL = "admin@example.com"
SUPERADMIN_PASSWORD = "superadmin-pass"
AGENT_KEY = "test-agent-key-0123456789"


def make_settings(
    tmp_path: Path,
    *,
    modules_dir: Path | None = None,
    auto_mode: bool = False,
    name: str = "test.db",
    backup_keep: int = 7,
    backup_encryption_key: str | None = None,
    backup_scheduler_enabled: bool = False,
    enabled_modules: list[str] | None = None,
    migration_inline_limit: int | None = None,
    migration_batch_size: int | None = None,
    migration_worker_enabled: bool = True,
    token_ttl_seconds: int | None = None,
    refresh_token_ttl_seconds: int | None = None,
    password_min_length: int | None = None,
    login_max_attempts: int | None = None,
    login_lockout_seconds: int | None = None,
    password_reset_ttl_seconds: int | None = None,
    field_modules_allowlist: list[str] | None = None,
    cors_origins: list[str] | None = None,
    trusted_proxies: list[str] | None = None,
    hsts_enabled: bool | None = None,
    max_body_bytes: int | None = None,
    rate_limit_enabled: bool | None = None,
    rate_limit_window_seconds: int | None = None,
    rate_limit_ip_requests: int | None = None,
    rate_limit_subject_requests: int | None = None,
    rate_limit_login_requests: int | None = None,
    rate_limit_reset_requests: int | None = None,
    task_queue_worker_enabled: bool | None = None,
    task_queue_poll_seconds: float | None = None,
    task_queue_lock_seconds: int | None = None,
    task_queue_retry_base_seconds: int | None = None,
    task_queue_max_attempts: int | None = None,
    attachments_dir: Path | None = None,
    attachment_max_bytes: int | None = None,
    attachment_link_ttl_seconds: int | None = None,
    import_inline_limit: int | None = None,
    import_max_rows: int | None = None,
    export_max_rows: int | None = None,
    webhook_allow_private: bool | None = None,
    webhook_timeout_seconds: float | None = None,
    webhook_max_response_bytes: int | None = None,
    automation_max_depth: int | None = None,
    default_locale: str | None = None,
    locales: list[str] | None = None,
) -> Settings:
    extra: dict[str, Any] = {}
    if enabled_modules is not None:
        extra["enabled_modules"] = enabled_modules
    if migration_inline_limit is not None:
        extra["migration_inline_limit"] = migration_inline_limit
    if migration_batch_size is not None:
        extra["migration_batch_size"] = migration_batch_size
    if token_ttl_seconds is not None:
        extra["token_ttl_seconds"] = token_ttl_seconds
    if refresh_token_ttl_seconds is not None:
        extra["refresh_token_ttl_seconds"] = refresh_token_ttl_seconds
    if password_min_length is not None:
        extra["password_min_length"] = password_min_length
    if login_max_attempts is not None:
        extra["login_max_attempts"] = login_max_attempts
    if login_lockout_seconds is not None:
        extra["login_lockout_seconds"] = login_lockout_seconds
    if password_reset_ttl_seconds is not None:
        extra["password_reset_ttl_seconds"] = password_reset_ttl_seconds
    if field_modules_allowlist is not None:
        extra["field_modules_allowlist"] = field_modules_allowlist
    if cors_origins is not None:
        extra["cors_origins"] = cors_origins
    if trusted_proxies is not None:
        extra["trusted_proxies"] = trusted_proxies
    if hsts_enabled is not None:
        extra["hsts_enabled"] = hsts_enabled
    if max_body_bytes is not None:
        extra["max_body_bytes"] = max_body_bytes
    if rate_limit_enabled is not None:
        extra["rate_limit_enabled"] = rate_limit_enabled
    if rate_limit_window_seconds is not None:
        extra["rate_limit_window_seconds"] = rate_limit_window_seconds
    if rate_limit_ip_requests is not None:
        extra["rate_limit_ip_requests"] = rate_limit_ip_requests
    if rate_limit_subject_requests is not None:
        extra["rate_limit_subject_requests"] = rate_limit_subject_requests
    if rate_limit_login_requests is not None:
        extra["rate_limit_login_requests"] = rate_limit_login_requests
    if rate_limit_reset_requests is not None:
        extra["rate_limit_reset_requests"] = rate_limit_reset_requests
    if task_queue_worker_enabled is not None:
        extra["task_queue_worker_enabled"] = task_queue_worker_enabled
    if task_queue_poll_seconds is not None:
        extra["task_queue_poll_seconds"] = task_queue_poll_seconds
    if task_queue_lock_seconds is not None:
        extra["task_queue_lock_seconds"] = task_queue_lock_seconds
    if task_queue_retry_base_seconds is not None:
        extra["task_queue_retry_base_seconds"] = task_queue_retry_base_seconds
    if task_queue_max_attempts is not None:
        extra["task_queue_max_attempts"] = task_queue_max_attempts
    if attachment_max_bytes is not None:
        extra["attachment_max_bytes"] = attachment_max_bytes
    if attachment_link_ttl_seconds is not None:
        extra["attachment_link_ttl_seconds"] = attachment_link_ttl_seconds
    if import_inline_limit is not None:
        extra["import_inline_limit"] = import_inline_limit
    if import_max_rows is not None:
        extra["import_max_rows"] = import_max_rows
    if export_max_rows is not None:
        extra["export_max_rows"] = export_max_rows
    if webhook_allow_private is not None:
        extra["webhook_allow_private"] = webhook_allow_private
    if webhook_timeout_seconds is not None:
        extra["webhook_timeout_seconds"] = webhook_timeout_seconds
    if webhook_max_response_bytes is not None:
        extra["webhook_max_response_bytes"] = webhook_max_response_bytes
    if automation_max_depth is not None:
        extra["automation_max_depth"] = automation_max_depth
    if default_locale is not None:
        extra["default_locale"] = default_locale
    if locales is not None:
        extra["locales"] = locales
    if attachments_dir is not None:
        extra["attachments_dir"] = attachments_dir
    return Settings(
        database_url=f"sqlite:///{(tmp_path / name).as_posix()}",
        secret_key="test-secret-key-0123456789-abcdefghij",
        superadmin_email=SUPERADMIN_EMAIL,
        superadmin_password=SUPERADMIN_PASSWORD,
        mcp_api_key=AGENT_KEY,
        auto_mode=auto_mode,
        field_modules_dir=modules_dir or FIELD_MODULES_DIR,
        backup_dir=tmp_path / "backups",
        backup_keep=backup_keep,
        backup_encryption_key=backup_encryption_key,
        backup_scheduler_enabled=backup_scheduler_enabled,
        migration_worker_enabled=migration_worker_enabled,
        **extra,
    )


def run_async[T](coro: Awaitable[T]) -> T:
    return asyncio.run(coro)


def build_app(settings: Settings, *, module_registry: ModuleRegistry | None = None) -> FastAPI:
    app = create_app(settings, module_registry=module_registry)
    asyncio.run(create_schema(app.state.ctx.engine))

    async def _bootstrap_trust() -> None:
        async with app.state.ctx.session_factory() as session:
            await modules_service.bootstrap_module_trust(session, settings)
            await session.commit()

    asyncio.run(_bootstrap_trust())
    return app


def agent_headers() -> dict[str, str]:
    return {"X-CRM-Agent-Key": AGENT_KEY}


def login(
    client: TestClient,
    email: str = SUPERADMIN_EMAIL,
    password: str = SUPERADMIN_PASSWORD,
) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_draft(
    client: TestClient,
    operations: list[dict[str, Any]] | None = None,
    *,
    headers: dict[str, str] | None = None,
    **payload: Any,
) -> dict[str, Any]:
    body = dict(payload)
    if operations is not None:
        body["operations"] = operations
    response = client.post("/api/drafts", json=body, headers=headers or agent_headers())
    assert response.status_code in {200, 201}, response.text
    return response.json()


def preview_draft(
    client: TestClient,
    draft_id: int,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = client.get(f"/api/drafts/{draft_id}/preview", headers=headers or agent_headers())
    assert response.status_code == 200, response.text
    return response.json()


def apply_draft(
    client: TestClient,
    draft_id: int,
    *,
    confirm: bool = False,
    headers: dict[str, str] | None = None,
):
    return client.post(
        f"/api/drafts/{draft_id}/apply",
        json={"confirm_destructive": confirm},
        headers=headers or agent_headers(),
    )


def collection_schema(
    client: TestClient,
    slug: str,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = client.get(f"/api/collections/{slug}", headers=headers or agent_headers())
    assert response.status_code == 200, response.text
    return response.json()


def make_collection(
    client: TestClient,
    *,
    slug: str = "deals",
    name: str = "Сделки",
    fields: list[dict[str, Any]] | None = None,
    menu: bool = True,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    resolved_headers = headers or agent_headers()
    resolved_fields = fields if fields is not None else [
        {"key": "title", "label": "Название", "type": "text", "required": True},
    ]
    operations: list[dict[str, Any]] = [
        {
            "op": "create_collection",
            "slug": slug,
            "name": name,
            "view": {"kind": "table"},
            "fields": resolved_fields,
        },
    ]
    if menu:
        operations.append({"op": "upsert_menu_item", "label": name, "collection": slug})
    draft = create_draft(client, operations, headers=resolved_headers)
    response = apply_draft(client, draft["id"], headers=resolved_headers)
    assert response.status_code == 200, response.text
    return collection_schema(client, slug, headers=resolved_headers)


def insert_record(
    client: TestClient,
    slug: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
):
    return client.post(
        f"/api/collections/{slug}/records",
        json=payload,
        headers=headers or agent_headers(),
    )


def list_records(
    client: TestClient,
    slug: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = client.get(
        f"/api/collections/{slug}/records",
        params=params or {},
        headers=headers or agent_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def navigation(client: TestClient, *, headers: dict[str, str] | None = None) -> dict[str, Any]:
    response = client.get("/api/navigation", headers=headers or agent_headers())
    assert response.status_code == 200, response.text
    return response.json()


def audit_entries(
    client: TestClient,
    *,
    headers: dict[str, str] | None = None,
    **params: Any,
) -> list[dict[str, Any]]:
    response = client.get("/api/audit", params=params, headers=headers or agent_headers())
    assert response.status_code == 200, response.text
    return response.json()["items"]


def copy_field_modules(target: Path) -> Path:
    import shutil

    target.mkdir(parents=True, exist_ok=True)
    for child in FIELD_MODULES_DIR.iterdir():
        if child.is_dir():
            shutil.copytree(child, target / child.name)
    return target


def write_module(
    directory: Path,
    name: str,
    *,
    version: str = "1.0.0",
    core_compat: str = ">=0.1.0 <1.0.0",
    title: str = "Модуль",
    module_source: str | None = None,
    manifest_extra: dict[str, Any] | None = None,
) -> Path:
    target = directory / name
    target.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "name": name,
        "version": version,
        "core_compat": core_compat,
        "title": title,
        "description": "",
        "input_component": f"{name.title()}Field",
        "config_schema": {},
        "value_schema": {},
        "migrations": [],
    }
    if manifest_extra:
        manifest.update(manifest_extra)
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if module_source is not None:
        (target / "module.py").write_text(module_source, encoding="utf-8")
    return target
