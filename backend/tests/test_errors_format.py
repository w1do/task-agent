from __future__ import annotations

import io
import json
import sys

import structlog
from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, make_settings

from crm_core.logging import configure_logging


def test_error_uses_trace_id_from_header(client: TestClient) -> None:
    headers = {
        "X-Request-ID": "request-from-client",
        "X-Trace-ID": "trace-from-client",
    }
    response = client.get("/api/navigation", headers=headers)
    assert response.status_code == 401
    assert response.headers["X-Request-ID"] == "request-from-client"
    assert response.headers["X-Trace-ID"] == "trace-from-client"
    body = response.json()
    assert set(body["error"]) == {"code", "message", "details", "trace_id"}
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["error"]["trace_id"] == "trace-from-client"


def test_validation_error_generates_trace_id(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    trace_id = error["trace_id"]
    assert isinstance(trace_id, str)
    assert len(trace_id) == 32
    assert response.headers["X-Trace-ID"] == trace_id
    assert len(response.headers["X-Request-ID"]) == 32


def test_internal_error_hides_traceback_and_secrets(client: TestClient) -> None:
    def explode() -> dict[str, str]:
        raise RuntimeError(f"секрет {AGENT_KEY} сломался")

    client.app.add_api_route("/api/test-explode", explode)
    response = client.get("/api/test-explode", headers={"X-Trace-ID": "trace-boom"})
    assert response.status_code == 500
    assert response.headers["X-Trace-ID"] == "trace-boom"
    body = response.json()
    assert set(body["error"]) == {"code", "message", "details", "trace_id"}
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["trace_id"] == "trace-boom"
    assert "Traceback" not in response.text
    assert AGENT_KEY not in response.text
    assert "сломался" not in response.text


def test_request_logs_are_json_with_masked_secrets(tmp_path, monkeypatch) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    settings = make_settings(tmp_path, name="logs.db")
    configure_logging(settings)
    app = build_app(settings)

    def explode() -> dict[str, str]:
        raise RuntimeError(f"boom {AGENT_KEY}")

    app.add_api_route("/api/test-boom", explode)
    with TestClient(app) as client:
        response = client.get("/api/test-boom", headers={"X-Trace-ID": "trace-log"})
        structlog.get_logger("test").info(
            "probe",
            password="superadmin-pass",
            api_key=AGENT_KEY,
        )
    assert response.status_code == 500
    output = stream.getvalue()
    entries = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    completed = [
        entry
        for entry in entries
        if entry.get("event") == "request_completed" and entry.get("trace_id") == "trace-log"
    ]
    assert completed
    assert completed[0]["status"] == 500
    assert completed[0]["method"] == "GET"
    assert completed[0]["path"] == "/api/test-boom"
    failures = [entry for entry in entries if entry.get("event") == "unhandled_request_error"]
    assert failures
    assert "Traceback" in str(failures[0].get("exception", ""))
    probes = [entry for entry in entries if entry.get("event") == "probe"]
    assert probes
    assert probes[0]["password"] == "***"
    assert probes[0]["api_key"] == "***"
    assert AGENT_KEY not in output
    assert "superadmin-pass" not in output
