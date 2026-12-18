from __future__ import annotations

import base64
import io
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, build_app, make_settings, run_async
from openpyxl import Workbook

from crm_domain.task_queue import service as queue_service

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def _import(
    client: TestClient,
    *,
    entity_type: str = "contact",
    filename: str = "contacts.csv",
    content: bytes,
    mapping: dict[str, str],
    **options,
):
    return client.post(
        "/api/crm/imports",
        data={
            "entity_type": entity_type,
            "mapping": __import__("json").dumps(mapping),
            **{key: str(value).lower() for key, value in options.items()},
        },
        files={"file": (filename, content, "text/csv")},
        headers=HEADERS,
    )


def test_csv_import_report_dry_run_and_upsert(client: TestClient, admin_headers) -> None:
    csv_data = (
        "Имя,Email,Телефон,Компания\n"
        "Анна,anna@example.com,+79990000001,\n"
        ",bad@example.com,+79990000002,\n"
        "Борис,boris@example.com,,not-int\n"
    ).encode()
    mapping = {
        "Имя": "name",
        "Email": "email",
        "Телефон": "phone",
        "Компания": "company_id",
    }

    dry = _import(client, content=csv_data, mapping=mapping, dry_run="true")
    assert dry.status_code == 201, dry.text
    report = dry.json()
    assert report["dry_run"] is True
    assert report["total_rows"] == 3
    assert report["created_rows"] == 2
    assert report["skipped_rows"] == 1
    assert report["errors"][0]["row"] == 4
    assert report["errors"][0]["field"] == "company_id"
    assert client.get("/api/crm/contacts", headers=HEADERS).json()["total"] == 0

    imported = _import(client, content=csv_data, mapping=mapping)
    assert imported.status_code == 201, imported.text
    result = imported.json()
    assert result["created_rows"] == 2
    assert result["skipped_rows"] == 1
    assert result["errors"][0]["row"] == 4
    contacts = client.get("/api/crm/contacts", headers=HEADERS).json()
    assert contacts["total"] == 2
    anna = next(item for item in contacts["items"] if item["email"] == "anna@example.com")
    assert anna["phone"] == "+79990000001"

    upsert = _import(
        client,
        content="Имя,Email\nАнна Новая,anna@example.com\n".encode(),
        mapping={"Имя": "name", "Email": "email"},
        mode="upsert",
        upsert_key="email",
    )
    assert upsert.status_code == 201, upsert.text
    assert upsert.json()["updated_rows"] == 1
    assert upsert.json()["created_rows"] == 0
    updated = client.get(f"/api/crm/contacts/{anna['id']}", headers=HEADERS).json()
    assert updated["name"] == "Анна Новая"
    assert client.get("/api/crm/contacts", headers=HEADERS).json()["total"] == 2

    bad_mapping = _import(
        client,
        content=csv_data,
        mapping={"Имя": "unknown_field"},
    )
    assert bad_mapping.status_code == 422
    assert bad_mapping.json()["error"]["code"] == "VALIDATION_ERROR"


def test_xlsx_import_and_deal_mapping(client: TestClient) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Заголовок", "Сумма", "Внешний"])
    sheet.append(["Сделка из файла", "15000", "ext-1"])
    output = io.BytesIO()
    workbook.save(output)
    response = client.post(
        "/api/crm/imports",
        data={
            "entity_type": "deal",
            "mapping": '{"Заголовок":"title","Сумма":"amount_minor","Внешний":"external_id"}',
        },
        files={
            "file": (
                "deals.xlsx",
                output.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["created_rows"] == 1
    deals = client.get("/api/crm/deals", headers=HEADERS).json()
    assert deals["total"] == 1
    assert deals["items"][0]["amount_minor"] == 15000
    assert deals["items"][0]["external_id"] == "ext-1"


def test_large_import_goes_through_task_queue(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="import-queue.db",
        task_queue_worker_enabled=False,
        import_inline_limit=1,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        content = "name,email\nАнна,a@example.com\nБорис,b@example.com\n".encode()
        response = _import(
            client,
            content=content,
            mapping={"name": "name", "email": "email"},
        )
        assert response.status_code == 201, response.text
        job = response.json()
        assert job["status"] == "pending"
        import_id = job["id"]
        status = client.get(f"/api/crm/imports/{import_id}", headers=HEADERS).json()
        assert status["status"] == "pending"
        jobs = client.get("/api/jobs", params={"kind": "crm.import.process"}, headers=HEADERS).json()
        assert jobs["total"] == 1

        ctx = app.state.ctx
        processed = run_async(queue_service.process_once(ctx))
        assert processed is not None
        assert processed["status"] == "succeeded"
        final = client.get(f"/api/crm/imports/{import_id}", headers=HEADERS).json()
        assert final["status"] == "completed"
        assert final["created_rows"] == 2
        assert client.get("/api/crm/contacts", headers=HEADERS).json()["total"] == 2


def test_import_base64_endpoint_and_limits(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        name="import-base64.db",
        task_queue_worker_enabled=False,
        import_max_rows=2,
    )
    app = build_app(settings)
    with TestClient(app) as client:
        content = "name,email\nАнна,a@example.com\n".encode()
        response = client.post(
            "/api/crm/imports/base64",
            json={
                "entity_type": "contact",
                "filename": "contacts.csv",
                "content_base64": base64.b64encode(content).decode("ascii"),
                "mapping": {"name": "name", "email": "email"},
            },
            headers=HEADERS,
        )
        assert response.status_code == 201, response.text
        assert response.json()["created_rows"] == 1
        too_many = client.post(
            "/api/crm/imports/base64",
            json={
                "entity_type": "contact",
                "filename": "contacts.csv",
                "content_base64": base64.b64encode(
                    b"name,email\nA,a@e.ru\nB,b@e.ru\nC,c@e.ru\n"
                ).decode("ascii"),
                "mapping": {"name": "name", "email": "email"},
            },
            headers=HEADERS,
        )
        assert too_many.status_code == 422
