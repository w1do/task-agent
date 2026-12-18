from __future__ import annotations

import os
import secrets
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, login, make_settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from crm_core.db import to_sync_url


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings) -> Iterator[TestClient]:
    app = build_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def agent_headers() -> dict[str, str]:
    return {"X-CRM-Agent-Key": AGENT_KEY}


@pytest.fixture
def admin_headers(client: TestClient) -> dict[str, str]:
    return login(client)


@pytest.fixture
def pg_url() -> Iterator[str]:
    base = os.environ.get("CRM_TEST_DATABASE_URL")
    if not base:
        pytest.skip("CRM_TEST_DATABASE_URL не задан")
    url = make_url(to_sync_url(base))
    name = f"crm_test_{secrets.token_hex(6)}"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        yield url.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
