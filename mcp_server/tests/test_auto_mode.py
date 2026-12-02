"""Auto mode: the core applies additive drafts immediately and the tool reports it."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


async def test_additive_change_is_applied_automatically(auto_stack):
    result = await auto_stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "view": {"kind": "table"},
            "fields": [{"key": "title", "label": "Название", "type": "text", "required": True}],
        },
    )
    assert result["applied"] is True
    assert result["preview"] is None
    assert result["result"]["collections"][0]["slug"] == "deals"
    assert result["draft"]["status"] == "applied"
    assert "авторежим" in result["message"]

    navigation = await auto_stack.call("get_navigation")
    assert "deals" in {section["slug"] for section in navigation["sections"]}


async def test_destructive_change_is_not_auto_applied(auto_stack):
    await auto_stack.call(
        "create_collection",
        {
            "slug": "deals",
            "name": "Сделки",
            "fields": [
                {"key": "title", "label": "Название", "type": "text", "required": True},
                {"key": "amount", "label": "Сумма", "type": "number"},
            ],
        },
    )
    result = await auto_stack.call("remove_field", {"slug": "deals", "key": "amount"})
    assert result["applied"] is False
    assert result["preview"]["classification"] == "destructive"
    assert result["draft"]["status"] == "pending"

    schema = await auto_stack.call("get_collection_schema", {"slug": "deals"})
    assert "amount" in {field["key"] for field in schema["fields"]}
