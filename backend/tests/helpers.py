"""Shared helpers for the API test suite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crm_core.config import Settings
from crm_core.db import Base
from crm_core.main import create_app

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
) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / name).as_posix()}",
        secret_key="test-secret-key-0123456789-abcdefghij",
        superadmin_email=SUPERADMIN_EMAIL,
        superadmin_password=SUPERADMIN_PASSWORD,
        mcp_api_key=AGENT_KEY,
        auto_mode=auto_mode,
        field_modules_dir=modules_dir or FIELD_MODULES_DIR,
    )


def build_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    Base.metadata.create_all(app.state.ctx.engine)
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
