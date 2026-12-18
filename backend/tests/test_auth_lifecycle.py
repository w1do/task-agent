from __future__ import annotations

from fastapi.testclient import TestClient
from helpers import (
    AGENT_KEY,
    SUPERADMIN_EMAIL,
    SUPERADMIN_PASSWORD,
    audit_entries,
    build_app,
    login,
    make_settings,
)


def _client(tmp_path, name: str = "auth.db", **kwargs):
    settings = make_settings(tmp_path, name=name, **kwargs)
    app = build_app(settings)
    return TestClient(app), settings


def _login_full(client, email: str = SUPERADMIN_EMAIL, password: str = SUPERADMIN_PASSWORD) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_refresh_and_rotates_with_reuse_detection(tmp_path):
    client, settings = _client(tmp_path)
    with client:
        body = _login_full(client)
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["refresh_token"]
        assert body["expires_in"] == settings.token_ttl_seconds
        assert body["refresh_expires_in"] == settings.refresh_token_ttl_seconds
        assert body["user"]["email"] == SUPERADMIN_EMAIL

        refreshed = client.post(
            "/api/auth/refresh",
            json={"refresh_token": body["refresh_token"]},
        )
        assert refreshed.status_code == 200, refreshed.text
        rotated = refreshed.json()
        assert rotated["refresh_token"] != body["refresh_token"]
        assert client.get("/api/auth/me", headers=_bearer(rotated["access_token"])).status_code == 200

        reused = client.post(
            "/api/auth/refresh",
            json={"refresh_token": body["refresh_token"]},
        )
        assert reused.status_code == 401
        assert reused.json()["error"]["details"]["reuse_detected"] is True

        assert client.post(
            "/api/auth/refresh",
            json={"refresh_token": rotated["refresh_token"]},
        ).status_code == 401
        assert client.get(
            "/api/auth/me",
            headers=_bearer(rotated["access_token"]),
        ).status_code == 401
        failures = audit_entries(
            client,
            headers=_bearer(_login_full(client)["access_token"]),
            operation="auth.refresh",
            result="failure",
        )
        assert failures


def test_logout_revokes_access_and_refresh_tokens(tmp_path):
    client, _settings = _client(tmp_path)
    with client:
        first = _login_full(client)
        second = _login_full(client)
        logged_out = client.post(
            "/api/auth/logout",
            json={"refresh_token": first["refresh_token"]},
            headers=_bearer(first["access_token"]),
        )
        assert logged_out.status_code == 200
        assert logged_out.json() == {"logged_out": True}
        assert client.get("/api/auth/me", headers=_bearer(first["access_token"])).status_code == 401
        assert client.post(
            "/api/auth/refresh",
            json={"refresh_token": first["refresh_token"]},
        ).status_code == 401

        logout_all = client.post(
            "/api/auth/logout",
            headers=_bearer(second["access_token"]),
        )
        assert logout_all.status_code == 200
        assert client.get("/api/auth/me", headers=_bearer(second["access_token"])).status_code == 401


def test_password_change_policy_revokes_sessions_and_audits(tmp_path):
    client, settings = _client(tmp_path, password_min_length=8)
    with client:
        admin = login(client)
        created = client.post(
            "/api/users",
            json={"email": "user@example.com", "password": "old-password"},
            headers=admin,
        )
        assert created.status_code == 201, created.text
        short = client.post(
            "/api/users",
            json={"email": "short@example.com", "password": "short"},
            headers=admin,
        )
        assert short.status_code == 422
        assert short.json()["error"]["details"]["min_length"] == settings.password_min_length

        session = _login_full(client, "user@example.com", "old-password")
        headers = _bearer(session["access_token"])
        wrong = client.post(
            "/api/auth/password",
            json={"current_password": "wrong", "new_password": "new-password"},
            headers=headers,
        )
        assert wrong.status_code == 401
        too_short = client.post(
            "/api/auth/password",
            json={"current_password": "old-password", "new_password": "short"},
            headers=headers,
        )
        assert too_short.status_code == 422
        changed = client.post(
            "/api/auth/password",
            json={"current_password": "old-password", "new_password": "new-password"},
            headers=headers,
        )
        assert changed.status_code == 200, changed.text
        assert changed.json() == {"password_changed": True}

        assert client.get("/api/auth/me", headers=headers).status_code == 401
        assert client.post(
            "/api/auth/refresh",
            json={"refresh_token": session["refresh_token"]},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": "user@example.com", "password": "old-password"},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": "user@example.com", "password": "new-password"},
        ).status_code == 200
        entries = audit_entries(
            client,
            headers=admin,
            operation="auth.password_change",
            result="success",
        )
        assert entries
        assert entries[0]["target"] == "user:user@example.com"


def test_admin_password_reset_returns_one_time_token(tmp_path):
    client, _settings = _client(tmp_path)
    with client:
        admin = login(client)
        user = client.post(
            "/api/users",
            json={"email": "reset@example.com", "password": "start-password"},
            headers=admin,
        ).json()
        issued = client.post(f"/api/users/{user['id']}/reset-password", headers=admin)
        assert issued.status_code == 200, issued.text
        token = issued.json()["token"]
        assert issued.json()["expires_in"] > 0
        assert issued.json()["user_id"] == user["id"]

        session = _login_full(client, "reset@example.com", "start-password")
        reset = client.post(
            "/api/auth/password/reset",
            json={"token": token, "new_password": "reset-password"},
        )
        assert reset.status_code == 200, reset.text
        assert reset.json() == {"password_reset": True}
        assert client.get(
            "/api/auth/me",
            headers=_bearer(session["access_token"]),
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": "reset@example.com", "password": "start-password"},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": "reset@example.com", "password": "reset-password"},
        ).status_code == 200

        reused = client.post(
            "/api/auth/password/reset",
            json={"token": token, "new_password": "another-password"},
        )
        assert reused.status_code == 401
        invalid = client.post(
            "/api/auth/password/reset",
            json={"token": "invalid-token", "new_password": "another-password"},
        )
        assert invalid.status_code == 401
        failures = audit_entries(
            client,
            headers=admin,
            operation="auth.password_reset",
            result="failure",
        )
        assert failures


def test_login_attempts_are_limited_and_persisted(tmp_path):
    client, _settings = _client(tmp_path, login_max_attempts=3, login_lockout_seconds=60)
    with client:
        admin = login(client)
        client.post(
            "/api/users",
            json={"email": "lock@example.com", "password": "correct-password"},
            headers=admin,
        )
        for _ in range(2):
            failed = client.post(
                "/api/auth/login",
                json={"email": "lock@example.com", "password": "wrong"},
            )
            assert failed.status_code == 401
        locked = client.post(
            "/api/auth/login",
            json={"email": "lock@example.com", "password": "wrong"},
        )
        assert locked.status_code == 429
        assert locked.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"

        still_locked = client.post(
            "/api/auth/login",
            json={"email": "lock@example.com", "password": "correct-password"},
        )
        assert still_locked.status_code == 429

        users = client.get("/api/users", headers=admin).json()["items"]
        locked_user = next(item for item in users if item["email"] == "lock@example.com")
        assert locked_user["locked_until"] is not None

        token = client.post(
            f"/api/users/{locked_user['id']}/reset-password",
            headers=admin,
        ).json()["token"]
        assert client.post(
            "/api/auth/password/reset",
            json={"token": token, "new_password": "correct-password"},
        ).status_code == 200
        assert client.post(
            "/api/auth/login",
            json={"email": "lock@example.com", "password": "correct-password"},
        ).status_code == 200
        entries = audit_entries(
            client,
            headers=admin,
            operation="auth.login",
            result="failure",
            actor_id="lock@example.com",
        )
        assert entries


def test_legacy_agent_key_still_authenticates_without_refresh(tmp_path):
    client, _settings = _client(tmp_path)
    with client:
        me = client.get("/api/auth/me", headers={"X-CRM-Agent-Key": AGENT_KEY})
        assert me.status_code == 200
        assert me.json()["legacy_key"] is True
