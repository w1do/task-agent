from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries, build_app, login, make_settings

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _contact(client: TestClient) -> int:
    response = client.post("/api/crm/contacts", json={"name": "Клиент"}, headers=HEADERS)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _upload(
    client: TestClient,
    contact_id: int,
    *,
    filename: str = "note.txt",
    content: bytes = b"hello attachment",
    content_type: str = "text/plain",
):
    return client.post(
        "/api/crm/attachments",
        data={"entity_type": "contact", "entity_id": str(contact_id)},
        files={"file": (filename, content, content_type)},
        headers=HEADERS,
    )


def test_attachment_upload_list_download_delete_and_audit(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, attachments_dir=tmp_path / "attachments")
    app = build_app(settings)
    with TestClient(app) as client:
        admin_headers = login(client)
        contact_id = _contact(client)
        uploaded = _upload(client, contact_id)
        assert uploaded.status_code == 201, uploaded.text
        attachment = uploaded.json()
        assert attachment["filename"] == "note.txt"
        assert attachment["content_type"] == "text/plain"
        assert attachment["size_bytes"] == len(b"hello attachment")
        stored = list((tmp_path / "attachments").iterdir())
        assert len(stored) == 1
        assert "note" not in stored[0].name

        listed = client.get(
            "/api/crm/attachments",
            params={"entity_type": "contact", "entity_id": contact_id},
            headers=HEADERS,
        )
        assert listed.status_code == 200, listed.text
        assert listed.json()["total"] == 1

        link = client.post(
            f"/api/crm/attachments/{attachment['id']}/download-link",
            headers=HEADERS,
        )
        assert link.status_code == 200, link.text
        link_payload = link.json()
        assert link_payload["token"]
        downloaded = client.get(link_payload["path"], headers=HEADERS)
        assert downloaded.status_code == 200
        assert downloaded.content == b"hello attachment"
        assert downloaded.headers["content-type"].startswith("text/plain")

        invalid = client.get(link_payload["path"] + "tampered", headers=HEADERS)
        assert invalid.status_code == 403
        assert invalid.json()["error"]["code"] == "INVALID_ATTACHMENT_LINK"

        timeline = client.get(f"/api/crm/timeline/contact/{contact_id}", headers=HEADERS).json()
        events = [item["data"].get("event") for item in timeline["items"]]
        assert "attachment.uploaded" in events

        deleted = client.delete(
            f"/api/crm/attachments/{attachment['id']}",
            headers=HEADERS,
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] is True
        assert not stored[0].exists()
        after = client.get(
            "/api/crm/attachments",
            params={"entity_type": "contact", "entity_id": contact_id},
            headers=HEADERS,
        )
        assert after.json()["total"] == 0
        operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
        assert {"crm.attachment.create", "crm.attachment.delete"} <= operations


def test_attachment_validation_limits_and_traversal(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        attachments_dir=tmp_path / "attachments",
        attachment_max_bytes=32,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        contact_id = _contact(client)
        too_large = _upload(client, contact_id, content=b"x" * 64)
        assert too_large.status_code == 413
        assert too_large.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        forbidden_type = _upload(
            client,
            contact_id,
            filename="virus.exe",
            content=b"MZ",
            content_type="application/octet-stream",
        )
        assert forbidden_type.status_code == 422
        assert forbidden_type.json()["error"]["code"] == "ATTACHMENT_TYPE_NOT_ALLOWED"

        mismatch = _upload(
            client,
            contact_id,
            filename="fake.pdf",
            content=b"not a pdf",
            content_type="application/pdf",
        )
        assert mismatch.status_code == 422
        assert mismatch.json()["error"]["code"] == "ATTACHMENT_CONTENT_MISMATCH"

        traversal = _upload(
            client,
            contact_id,
            filename="../../etc/passwd.txt",
            content=b"safe content",
        )
        assert traversal.status_code == 201, traversal.text
        assert traversal.json()["filename"] == "passwd.txt"
        files = list((tmp_path / "attachments").iterdir())
        assert len(files) == 1
        assert files[0].parent == (tmp_path / "attachments").resolve()
        assert "passwd" not in files[0].name

        pdf = _upload(
            client,
            contact_id,
            filename="doc.pdf",
            content=b"%PDF-1.4 small",
            content_type="application/pdf",
        )
        assert pdf.status_code == 201, pdf.text


def test_attachment_respects_parent_scope_and_mcp_base64(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, attachments_dir=tmp_path / "attachments")
    app = build_app(settings)
    with TestClient(app) as client:
        admin_headers = login(client)
        contact_id = _contact(client)
        encoded = base64.b64encode(b"mcp content").decode("ascii")
        uploaded = client.post(
            "/api/crm/attachments/base64",
            json={
                "entity_type": "contact",
                "entity_id": contact_id,
                "filename": "mcp.txt",
                "content_type": "text/plain",
                "content_base64": encoded,
            },
            headers=HEADERS,
        )
        assert uploaded.status_code == 201, uploaded.text
        attachment_id = uploaded.json()["id"]

        key = client.post(
            "/api/keys",
            json={"name": "attachments", "scopes": ["crm:attachments:read"]},
            headers=admin_headers,
        ).json()["key"]
        read_only = {"X-API-Key": key}
        denied = client.get(
            "/api/crm/attachments",
            params={"entity_type": "contact", "entity_id": contact_id},
            headers=read_only,
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "FORBIDDEN_SCOPE"
        assert denied.json()["error"]["details"]["required_scope"] == "crm:contacts:read"
        write_denied = client.delete(
            f"/api/crm/attachments/{attachment_id}",
            headers=read_only,
        )
        assert write_denied.status_code == 403

        missing_entity = _upload(client, 999999)
        assert missing_entity.status_code == 404
