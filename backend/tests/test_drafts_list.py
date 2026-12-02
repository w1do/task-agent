"""Draft listing: totals must reflect every matching row, not only the page."""

from __future__ import annotations

from helpers import agent_headers, apply_draft, create_draft


def test_drafts_total_counts_all_rows_when_limit_is_smaller(client):
    for index in range(3):
        create_draft(
            client,
            [{"op": "create_collection", "slug": f"draft-{index}", "name": f"Черновик {index}"}],
        )

    page = client.get("/api/drafts", params={"limit": 2}, headers=agent_headers()).json()
    assert len(page["items"]) == 2
    assert page["total"] == 3

    rest = client.get("/api/drafts", params={"limit": 2, "offset": 2}, headers=agent_headers()).json()
    assert len(rest["items"]) == 1
    assert rest["total"] == 3


def test_drafts_total_respects_status_filter(client):
    first = create_draft(
        client,
        [{"op": "create_collection", "slug": "applied", "name": "Применённый"}],
    )
    create_draft(client, [{"op": "create_collection", "slug": "pending", "name": "Ожидающий"}])
    applied = apply_draft(client, first["id"])
    assert applied.status_code == 200, applied.text

    all_drafts = client.get("/api/drafts", params={"limit": 1}, headers=agent_headers()).json()
    assert all_drafts["total"] == 2

    only_applied = client.get(
        "/api/drafts",
        params={"status": "applied", "limit": 1},
        headers=agent_headers(),
    ).json()
    assert len(only_applied["items"]) == 1
    assert only_applied["items"][0]["status"] == "applied"
    assert only_applied["total"] == 1
