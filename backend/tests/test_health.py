from __future__ import annotations

from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from helpers import build_app, make_settings, run_async

from alembic import command
from crm_core.config import BACKEND_DIR
from crm_core.db import create_async_engine_for_url


def test_health_answers_without_database(client: TestClient) -> None:
    original_engine = client.app.state.ctx.engine
    broken_engine = create_async_engine_for_url("sqlite:////nonexistent-directory/crm.db")
    client.app.state.ctx.engine = broken_engine
    try:
        response = client.get("/health")
    finally:
        client.app.state.ctx.engine = original_engine
        run_async(broken_engine.dispose())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_not_ready_without_migrations(client: TestClient) -> None:
    response = client.get("/ready")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "not_ready"
    assert error["trace_id"] == response.headers["X-Trace-ID"]


def test_ready_reports_not_ready_when_database_unavailable(client: TestClient) -> None:
    original_engine = client.app.state.ctx.engine
    broken_engine = create_async_engine_for_url("sqlite:////nonexistent-directory/crm.db")
    client.app.state.ctx.engine = broken_engine
    try:
        response = client.get("/ready")
    finally:
        client.app.state.ctx.engine = original_engine
        run_async(broken_engine.dispose())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_ready"


def test_ready_after_alembic_upgrade_head(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path, name="ready.db")
    monkeypatch.setenv("DATABASE_URL", settings.database_url)
    command.upgrade(AlembicConfig(str(BACKEND_DIR / "alembic.ini")), "head")
    app = build_app(settings)
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
