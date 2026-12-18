from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, make_settings

from crm_core.http_security import sanitize_header_value


def _client(tmp_path: Path, name: str, **kwargs) -> TestClient:
    settings = make_settings(tmp_path, name=name, **kwargs)
    return TestClient(build_app(settings))


def test_security_headers_are_present_and_hsts_is_optional(tmp_path: Path) -> None:
    with _client(tmp_path, "headers.db") as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert "Strict-Transport-Security" not in response.headers

        denied = client.get("/api/navigation")
        assert denied.status_code == 401
        assert denied.headers["X-Content-Type-Options"] == "nosniff"

    with _client(tmp_path, "hsts.db", hsts_enabled=True) as client:
        response = client.get("/health")
        assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


def test_cors_uses_settings_allowlist_and_never_wildcard(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        "cors.db",
        cors_origins=["https://app.example.com", "*"],
    ) as client:
        allowed = client.options(
            "/api/navigation",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert allowed.headers.get("access-control-allow-credentials") == "true"
        assert allowed.headers.get("access-control-allow-origin") != "*"

        denied = client.options(
            "/api/navigation",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers

        simple = client.get("/health", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in simple.headers


def test_rate_limit_returns_429_with_retry_after_and_error_format(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        "rate-ip.db",
        rate_limit_ip_requests=2,
        rate_limit_subject_requests=100,
        rate_limit_login_requests=100,
    ) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health").status_code == 200
        limited = client.get("/health")
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) >= 1
        error = limited.json()["error"]
        assert error["code"] == "RATE_LIMITED"
        assert error["trace_id"] == limited.headers["X-Trace-ID"]
        assert limited.headers["X-Content-Type-Options"] == "nosniff"

        spoofed = client.get(
            "/health",
            headers={"X-Forwarded-For": "203.0.113.10, 198.51.100.7"},
        )
        assert spoofed.status_code == 429


def test_rate_limit_by_subject_and_login_stricter(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        "rate-subject.db",
        rate_limit_ip_requests=100,
        rate_limit_subject_requests=2,
        rate_limit_login_requests=100,
        rate_limit_reset_requests=100,
    ) as client:
        from helpers import login

        admin_headers = login(client)
        agent = {"X-CRM-Agent-Key": AGENT_KEY}
        assert client.get("/api/navigation", headers=agent).status_code == 200
        assert client.get("/api/navigation", headers=agent).status_code == 200
        blocked = client.get("/api/navigation", headers=agent)
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
        assert client.get("/api/auth/me", headers=admin_headers).status_code == 200

    with _client(
        tmp_path,
        "rate-login.db",
        rate_limit_ip_requests=100,
        rate_limit_subject_requests=100,
        rate_limit_login_requests=1,
        rate_limit_reset_requests=1,
    ) as client:
        first_login = client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"})
        assert first_login.status_code == 401
        second_login = client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"})
        assert second_login.status_code == 429
        assert second_login.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in second_login.headers

        first_reset = client.post(
            "/api/auth/reset-password",
            json={"token": "bad-token", "new_password": "new-password-123"},
        )
        assert first_reset.status_code == 401
        second_reset = client.post(
            "/api/auth/reset-password",
            json={"token": "bad-token", "new_password": "new-password-123"},
        )
        assert second_reset.status_code == 429


def test_forwarded_for_is_ignored_without_trusted_proxies(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        "xff-untrusted.db",
        rate_limit_ip_requests=1,
        rate_limit_subject_requests=100,
    ) as client:
        first = client.get("/health", headers={"X-Forwarded-For": "203.0.113.1"})
        assert first.status_code == 200
        second = client.get("/health", headers={"X-Forwarded-For": "203.0.113.2"})
        assert second.status_code == 429


def test_forwarded_for_is_used_with_trusted_proxies(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        "xff-trusted.db",
        trusted_proxies=["testclient"],
        rate_limit_ip_requests=1,
        rate_limit_subject_requests=100,
    ) as client:
        first = client.get("/health", headers={"X-Forwarded-For": "203.0.113.1"})
        assert first.status_code == 200
        same = client.get("/health", headers={"X-Forwarded-For": "203.0.113.1"})
        assert same.status_code == 429
        other = client.get("/health", headers={"X-Forwarded-For": "203.0.113.2"})
        assert other.status_code == 200


def test_body_size_limit_returns_413(tmp_path: Path) -> None:
    with _client(tmp_path, "body.db", max_body_bytes=1024) as client:
        response = client.post(
            "/api/auth/login",
            json={"email": "a@example.com", "password": "x" * 4000},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
        assert response.headers["X-Content-Type-Options"] == "nosniff"

        small = client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"})
        assert small.status_code == 401


def test_request_id_is_sanitized_and_cannot_forge_headers(tmp_path: Path) -> None:
    assert sanitize_header_value("abc\r\nX-Injected: 1") == "abcX-Injected: 1"
    assert sanitize_header_value("\n\t ") == ""
    with _client(tmp_path, "request-id.db") as client:
        response = client.get("/health", headers={"X-Request-ID": "req\twith space"})
        assert response.status_code == 200
        assert response.headers["X-Request-ID"] == "reqwith space"
        assert "X-Injected" not in response.headers


def test_request_id_with_newline_does_not_inject_logs(tmp_path: Path, monkeypatch) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    settings = make_settings(tmp_path, name="request-id-logs.db")
    from crm_core.logging import configure_logging

    configure_logging(settings)
    app = build_app(settings)
    with TestClient(app) as client:
        response = client.get(
            "/health",
            headers={"X-Request-ID": "abc\tline", "X-Trace-ID": "trace\tline"},
        )
    assert response.status_code == 200
    assert "\n" not in response.headers["X-Request-ID"]
    output = stream.getvalue()
    entries = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    completed = [entry for entry in entries if entry.get("event") == "request_completed"]
    assert completed
    assert completed[0]["request_id"] == "abcline"


def test_authorization_and_tenant_headers_with_injection_do_not_break(client: TestClient) -> None:
    bad_headers = [
        {"Authorization": "Bearer x' OR '1'='1"},
        {"Authorization": "Bearer line1\rline2"},
        {"X-API-Key": "x'; DROP TABLE users; --"},
        {"X-CRM-Agent-Key": "x' UNION SELECT 1 --"},
    ]
    for headers in bad_headers:
        response = client.get("/api/navigation", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
    for value in ("x' OR '1'='1", "default; DROP TABLE tenants", "unknown"):
        response = client.get("/health", headers={"X-Tenant": value})
        assert response.status_code in {200, 404}
    from helpers import login

    admin_headers = login(client)
    tenant_injection = client.get(
        "/api/tenants",
        headers={**admin_headers, "X-Tenant": "x' OR '1'='1"},
    )
    assert tenant_injection.status_code in {404, 422}
    tables = client.get("/api/navigation", headers={"X-API-Key": "x' OR '1'='1"})
    assert tables.status_code == 401
