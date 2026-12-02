"""Last name field module: trims whitespace and normalizes the first letter."""

from __future__ import annotations

from typing import Any


def validate(value: Any, config: dict[str, Any]) -> str:
    if not isinstance(value, str):
        raise ValueError("фамилия должна быть строкой")
    text = " ".join(value.split())
    if not text:
        raise ValueError("фамилия не может быть пустой")
    max_length = int((config or {}).get("max_length") or 100)
    if len(text) > max_length:
        raise ValueError(f"фамилия длиннее {max_length} символов")
    return text[:1].upper() + text[1:]
