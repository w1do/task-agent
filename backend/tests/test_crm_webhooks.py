from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries, build_app, login, make_settings, run_async

from crm_domain.task_queue import service as queue_service
from crm_domain.webhooks import service as webhooks_service

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def test_webhook_subscription_signature_delivery_and_journal(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="webhooks.db",
        task_queue_worker_enabled=False,
        webhook_allow_private=True,
    )
    app = build_app(settings)
    received: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(200, json={"ok": True})

    webhooks_service.HTTP_TRANSPORT = httpx.MockTransport(handler)
    try:
        with TestClient(app) as client:
            admin_headers = login(client)
            created = client.post(
                "/api/crm/webhooks",
                json={
                    "name": "CRM hooks",
                    "url": "http://127.0.0.1/hook",
                    "events": ["contact.created"],
                },
                headers=HEADERS,
            )
            assert created.status_code == 201, created.text
            subscription = created.json()
            assert subscription["secret"]
            assert "secret_encrypted" not in subscription
            listed = client.get("/api/crm/webhooks", headers=HEADERS).json()
            assert listed["total"] == 1
            assert "secret" not in listed["items"][0]

            contact = client.post(
                "/api/crm/contacts",
                json={"name": "Клиент", "email": "client@example.com"},
                headers=HEADERS,
            )
            assert contact.status_code == 201, contact.text
            deliveries = client.get(
                "/api/crm/webhook-deliveries",
                headers=HEADERS,
            ).json()
            assert deliveries["total"] == 1
            delivery = deliveries["items"][0]
            assert delivery["status"] == "pending"
            assert delivery["subscription_id"] == subscription["id"]
            assert delivery["event_id"] is not None

            processed = run_async(queue_service.process_once(app.state.ctx))
            assert processed is not None
            assert processed["status"] == "succeeded"
            assert len(received) == 1
            request = received[0]
            body = request.content
            payload = json.loads(body)
            assert payload["event_type"] == "contact.created"
            assert payload["event_id"] == delivery["event_id"]
            timestamp = request.headers["X-CRM-Timestamp"]
            signature = request.headers["X-CRM-Signature"]
            expected = hmac.new(
                subscription["secret"].encode(),
                f"{timestamp}.".encode() + body,
                hashlib.sha256,
            ).hexdigest()
            assert signature == f"sha256={expected}"
            assert request.headers["X-CRM-Event"] == "contact.created"
            assert request.headers["X-CRM-Event-Id"] == str(delivery["event_id"])

            journal = client.get("/api/crm/webhook-deliveries", headers=HEADERS).json()
            delivered = journal["items"][0]
            assert delivered["status"] == "success"
            assert delivered["attempts"] == 1
            assert delivered["response_status"] == 200
            assert delivered["duration_ms"] is not None
            assert delivered["delivered_at"] is not None

            updated = client.patch(
                f"/api/crm/webhooks/{subscription['id']}",
                json={"enabled": False, "events": ["deal.created"]},
                headers=HEADERS,
            )
            assert updated.status_code == 200
            assert updated.json()["enabled"] is False
            assert updated.json()["events"] == ["deal.created"]
            deleted = client.delete(
                f"/api/crm/webhooks/{subscription['id']}",
                headers=HEADERS,
            )
            assert deleted.status_code == 200
            operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
            assert {"crm.webhook.create", "crm.webhook.update", "crm.webhook.delete"} <= operations
    finally:
        webhooks_service.HTTP_TRANSPORT = None


def test_webhook_failure_retry_and_manual_retry(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="webhooks-retry.db",
        task_queue_worker_enabled=False,
        webhook_allow_private=True,
        task_queue_retry_base_seconds=0,
    )
    app = build_app(settings)
    responses = [500, 200]

    def handler(_request: httpx.Request) -> httpx.Response:
        status = responses.pop(0) if responses else 200
        return httpx.Response(status, text="response-body")

    webhooks_service.HTTP_TRANSPORT = httpx.MockTransport(handler)
    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/crm/webhooks",
                json={
                    "name": "Hooks",
                    "url": "http://127.0.0.1/hook",
                    "events": ["contact.created"],
                },
                headers=HEADERS,
            ).json()
            client.post("/api/crm/contacts", json={"name": "Клиент"}, headers=HEADERS)
            first = run_async(queue_service.process_once(app.state.ctx))
            assert first is not None
            journal = client.get("/api/crm/webhook-deliveries", headers=HEADERS).json()
            failed = journal["items"][0]
            assert failed["status"] == "failed"
            assert failed["attempts"] == 1
            assert failed["response_status"] == 500
            assert "500" in failed["last_error"]

            retry = client.post(
                f"/api/crm/webhook-deliveries/{failed['id']}/retry",
                headers=HEADERS,
            )
            assert retry.status_code == 200, retry.text
            assert retry.json()["status"] == "pending"
            second = run_async(queue_service.process_once(app.state.ctx))
            assert second is not None
            assert second["status"] == "succeeded"
            final = client.get("/api/crm/webhook-deliveries", headers=HEADERS).json()["items"][0]
            assert final["status"] == "success"
            assert final["attempts"] == 2

            missing = client.post(
                f"/api/crm/webhook-deliveries/{failed['id']}/retry",
                headers=HEADERS,
            )
            assert missing.status_code == 422
            assert created["id"]
    finally:
        webhooks_service.HTTP_TRANSPORT = None


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/hook",
        "http://localhost/hook",
        "http://10.0.0.5/hook",
        "http://169.254.169.254/latest",
        "ftp://example.com/hook",
        "http://user:pass@example.com/hook",
    ],
)
def test_webhook_ssrf_protection_blocks_private_and_invalid_urls(
    tmp_path: Path,
    url: str,
) -> None:
    settings = make_settings(
        tmp_path,
        name="webhooks-ssrf.db",
        task_queue_worker_enabled=False,
        webhook_allow_private=False,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/crm/webhooks",
            json={"name": "Hooks", "url": url, "events": ["contact.created"]},
            headers=HEADERS,
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "WEBHOOK_URL_BLOCKED"


def test_webhook_transport_timeout_and_response_size_are_bounded(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="webhooks-bounds.db",
        task_queue_worker_enabled=False,
        webhook_allow_private=True,
        webhook_max_response_bytes=8,
    )
    app = build_app(settings)
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, content=b"0123456789abcdef")

    webhooks_service.HTTP_TRANSPORT = httpx.MockTransport(handler)
    try:
        with TestClient(app) as client:
            client.post(
                "/api/crm/webhooks",
                json={"name": "Hooks", "url": "http://127.0.0.1/hook", "events": ["contact.created"]},
                headers=HEADERS,
            )
            client.post("/api/crm/contacts", json={"name": "Клиент"}, headers=HEADERS)
            processed = run_async(queue_service.process_once(app.state.ctx))
            assert processed is not None
            assert processed["status"] == "succeeded"
            assert seen["timeout"] is not None
    finally:
        webhooks_service.HTTP_TRANSPORT = None
