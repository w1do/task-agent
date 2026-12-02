"""Pytest fixtures: an isolated SQLite database and a TestClient per test."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, login, make_settings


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
