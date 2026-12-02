"""The agent key must never leak into logs, settings or responses."""

from __future__ import annotations

import logging

import pytest
from helpers import AGENT_KEY, INITIALIZE_REQUEST, make_mcp_settings, open_http_client

pytestmark = pytest.mark.anyio


async def test_key_absent_from_logs_and_responses(stack, caplog):
    caplog.set_level(logging.DEBUG)
    responses: list[str] = []

    calls = [
        ("describe_project", {}),
        ("list_modules", {}),
        ("list_collections", {}),
        ("list_drafts", {}),
        ("get_settings", {}),
        ("get_catalog", {"markdown": True}),
        ("search_docs", {"query": "коллекц"}),
    ]
    for name, arguments in calls:
        result = await stack.session.call_tool(name, arguments)
        responses.append("".join(block.text for block in result.content if getattr(block, "text", None)))

    async with open_http_client(stack.server) as client:
        health = await client.get("/health")
        unauthorized = await client.post(
            "/mcp",
            json=INITIALIZE_REQUEST,
            headers={"X-CRM-Agent-Key": "wrong"},
        )
        authorized = await client.post(
            "/mcp",
            json=INITIALIZE_REQUEST,
            headers={"Authorization": f"Bearer {AGENT_KEY}", "Accept": "application/json, text/event-stream"},
        )

    combined = "\n".join(
        [
            caplog.text,
            health.text,
            unauthorized.text,
            authorized.text,
            *responses,
        ],
    )
    assert AGENT_KEY not in combined
    assert "wrong" not in unauthorized.text


def test_settings_repr_hides_key():
    settings = make_mcp_settings()
    assert AGENT_KEY not in repr(settings)
    assert settings.api_key == AGENT_KEY
