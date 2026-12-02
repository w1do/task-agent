"""First name field module: trims whitespace and normalizes the first letter."""

from __future__ import annotations

from typing import Any


def _normalize(value: Any, config: dict[str, Any], label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} должно быть строкой")
    text = " ".join(value.split())
    if not text:
        raise ValueError(f"{label} не может быть пустым")
    max_length = int((config or {}).get("max_length") or 100)
    if len(text) > max_length:
        raise ValueError(f"{label} длиннее {max_length} символов")
    return text[:1].upper() + text[1:]


def validate(value: Any, config: dict[str, Any]) -> str:
    return _normalize(value, config, "имя")
