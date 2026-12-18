from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from helpers import AGENT_KEY

from alembic import command
from crm_core.config import BACKEND_DIR, Settings
from crm_core.db import to_sync_url
from crm_core.main import create_app
from crm_core.services import modules as modules_service

SUPERADMIN_EMAIL = "admin@example.com"
SUPERADMIN_PASSWORD = "superadmin-pass"


def alembic_config(url: str) -> AlembicConfig:
    config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", to_sync_url(url).replace("%", "%%"))
    return config


def _run_alembic(url: str, action: str, revision: str) -> None:
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        config = alembic_config(url)
        if action == "upgrade":
            command.upgrade(config, revision)
        else:
            command.downgrade(config, revision)
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


def upgrade_db(url: str, revision: str = "head") -> None:
    _run_alembic(url, "upgrade", revision)


def downgrade_db(url: str, revision: str) -> None:
    _run_alembic(url, "downgrade", revision)


@asynccontextmanager
async def open_pg_client(settings: Settings) -> AsyncIterator[tuple[httpx.AsyncClient, FastAPI]]:
    app = create_app(settings)
    async with app.state.ctx.session_factory() as session:
        await modules_service.bootstrap_module_trust(session, settings)
        await session.commit()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, app


def agent_headers() -> dict[str, str]:
    return {"X-CRM-Agent-Key": AGENT_KEY}


async def login_async(
    client: httpx.AsyncClient,
    email: str = SUPERADMIN_EMAIL,
    password: str = SUPERADMIN_PASSWORD,
) -> dict[str, str]:
    response = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def create_draft_async(
    client: httpx.AsyncClient,
    operations: list[dict[str, Any]] | None = None,
    *,
    headers: dict[str, str] | None = None,
    **payload: Any,
) -> dict[str, Any]:
    body = dict(payload)
    if operations is not None:
        body["operations"] = operations
    response = await client.post(
        "/api/drafts",
        json=body,
        headers=headers or agent_headers(),
    )
    assert response.status_code in {200, 201}, response.text
    return response.json()


async def preview_draft_async(
    client: httpx.AsyncClient,
    draft_id: int,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(
        f"/api/drafts/{draft_id}/preview",
        headers=headers or agent_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def apply_draft_async(
    client: httpx.AsyncClient,
    draft_id: int,
    *,
    confirm: bool = False,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    return await client.post(
        f"/api/drafts/{draft_id}/apply",
        json={"confirm_destructive": confirm},
        headers=headers or agent_headers(),
    )


async def collection_schema_async(
    client: httpx.AsyncClient,
    slug: str,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(
        f"/api/collections/{slug}",
        headers=headers or agent_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def make_collection_async(
    client: httpx.AsyncClient,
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
    draft = await create_draft_async(client, operations, headers=resolved_headers)
    response = await apply_draft_async(client, draft["id"], headers=resolved_headers)
    assert response.status_code == 200, response.text
    return await collection_schema_async(client, slug, headers=resolved_headers)


async def insert_record_async(
    client: httpx.AsyncClient,
    slug: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    return await client.post(
        f"/api/collections/{slug}/records",
        json=payload,
        headers=headers or agent_headers(),
    )


async def list_records_async(
    client: httpx.AsyncClient,
    slug: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(
        f"/api/collections/{slug}/records",
        params=params or {},
        headers=headers or agent_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def pg_settings(tmp_path: Path, url: str, **overrides: Any) -> Settings:
    from helpers import make_settings

    settings = make_settings(tmp_path)
    return settings.model_copy(update={"database_url": url, **overrides})
