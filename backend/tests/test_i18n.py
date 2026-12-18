from __future__ import annotations

import inspect
import json
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, login, make_settings

from crm_core import errors as errors_module
from crm_core.errors import CODE_STATUS, CrmError

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}
CATALOG_DIR = Path(__file__).resolve().parents[1] / "crm_core" / "i18n"


def _error_codes() -> set[str]:
    codes = set(CODE_STATUS)
    for _, member in inspect.getmembers(errors_module, inspect.isclass):
        if issubclass(member, CrmError) and member is not CrmError:
            code = getattr(member, "code", None)
            if isinstance(code, str):
                codes.add(code)
    return codes


def _catalog(locale: str) -> dict[str, str]:
    return json.loads((CATALOG_DIR / f"{locale}.json").read_text(encoding="utf-8"))


def test_catalogs_cover_error_codes_without_orphans() -> None:
    codes = _error_codes()
    ru = _catalog("ru")
    en = _catalog("en")
    assert set(ru) == codes
    assert set(en) == codes
    assert all(ru[code].strip() for code in codes)
    assert all(en[code].strip() for code in codes)


def test_accept_language_and_project_locale_localize_messages(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, name="i18n.db", task_queue_worker_enabled=False)
    app = build_app(settings)
    with TestClient(app) as client:
        admin_headers = login(client)
        russian = client.get("/api/crm/contacts/999999", headers=HEADERS)
        assert russian.status_code == 404
        assert russian.json()["error"]["code"] == "NOT_FOUND"
        assert "не найден" in russian.json()["error"]["message"]

        english = client.get(
            "/api/crm/contacts/999999",
            headers={**HEADERS, "Accept-Language": "en-US,en;q=0.9"},
        )
        assert english.status_code == 404
        assert english.json()["error"]["code"] == "NOT_FOUND"
        assert english.json()["error"]["message"] == "Object not found"

        unknown = client.get(
            "/api/crm/contacts/999999",
            headers={**HEADERS, "Accept-Language": "de-DE"},
        )
        assert unknown.json()["error"]["message"] == russian.json()["error"]["message"]

        settings_payload = client.get("/api/settings", headers=HEADERS).json()
        assert settings_payload["locale"] == "ru"
        assert settings_payload["locales"] == ["ru", "en"]
        updated = client.put(
            "/api/settings",
            json={"locale": "en"},
            headers=admin_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["locale"] == "en"
        project_english = client.get("/api/crm/contacts/999999", headers=HEADERS)
        assert project_english.json()["error"]["message"] == "Object not found"
        invalid = client.put(
            "/api/settings",
            json={"locale": "de"},
            headers=admin_headers,
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


def test_user_locale_is_used_and_persisted(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="i18n-user.db",
        task_queue_worker_enabled=False,
        default_locale="ru",
    )
    app = build_app(settings)
    with TestClient(app) as client:
        admin_headers = login(client)
        created = client.post(
            "/api/users",
            json={
                "email": "locale@example.com",
                "password": "strong-password",
                "locale": "en",
            },
            headers=admin_headers,
        )
        assert created.status_code == 201, created.text
        assert created.json()["locale"] == "en"
        user_id = created.json()["id"]
        changed = client.put(
            f"/api/users/{user_id}/locale",
            json={"locale": "ru"},
            headers=admin_headers,
        )
        assert changed.status_code == 200
        assert changed.json()["locale"] == "ru"
        updated = client.put(
            f"/api/users/{user_id}/locale",
            json={"locale": "en"},
            headers=admin_headers,
        )
        assert updated.status_code == 200, updated.text
        user_headers = login(client, "locale@example.com", "strong-password")
        response = client.get("/api/crm/contacts/999999", headers=user_headers)
        assert response.status_code == 404
        assert response.json()["error"]["message"] == "Object not found"
