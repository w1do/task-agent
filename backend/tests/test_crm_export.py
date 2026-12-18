from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient
from helpers import AGENT_KEY, audit_entries
from openpyxl import load_workbook

HEADERS = {"X-CRM-Agent-Key": AGENT_KEY}


def test_csv_export_streams_filtered_rows_and_sanitizes_formulas(
    client: TestClient,
    admin_headers,
) -> None:
    first = client.post(
        "/api/crm/contacts",
        json={
            "name": "=CMD()",
            "email": "formula@example.com",
            "phone": "+79990000001",
            "tags": ["alpha"],
        },
        headers=HEADERS,
    )
    assert first.status_code == 201, first.text
    second = client.post(
        "/api/crm/contacts",
        json={"name": "Обычный", "email": "plain@example.com", "tags": ["beta"]},
        headers=HEADERS,
    )
    assert second.status_code == 201

    response = client.get(
        "/api/crm/export",
        params={"entity_type": "contact", "format": "csv", "tag": "alpha"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][0] == "id"
    assert len(rows) == 2
    header = rows[0]
    name_index = header.index("name")
    phone_index = header.index("phone")
    assert rows[1][name_index] == "'=CMD()"
    assert rows[1][phone_index] == "'+79990000001"

    operations = {entry["operation"] for entry in audit_entries(client, headers=admin_headers)}
    assert "crm.export" in operations


def test_xlsx_export_and_manager_filter(client: TestClient) -> None:
    client.post(
        "/api/crm/deals",
        json={"title": "Сделка", "amount_minor": 50000, "owner": "manager@example.com"},
        headers=HEADERS,
    )
    response = client.get(
        "/api/crm/export",
        params={"entity_type": "deal", "format": "xlsx", "owner": "manager@example.com"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    assert "spreadsheetml" in response.headers["content-type"]
    workbook = load_workbook(io.BytesIO(response.content))
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0][0] == "id"
    assert rows[0][1] == "title"
    assert rows[1][1] == "Сделка"
    title_index = rows[0].index("title")
    assert rows[1][title_index] == "Сделка"

    invalid = client.get(
        "/api/crm/export",
        params={"entity_type": "contact", "format": "pdf"},
        headers=HEADERS,
    )
    assert invalid.status_code == 422
