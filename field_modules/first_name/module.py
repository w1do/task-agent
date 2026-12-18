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


def migrate_value(old_type: str, new_type: str, value: Any) -> Any:
    if new_type != "first_name":
        raise ValueError(f"модуль first_name не умеет мигрировать в «{new_type}»")
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        raise ValueError("логическое значение не приводится к имени")
    if isinstance(value, (int, float)):
        return str(value)
    raise ValueError(f"миграция из «{old_type}» в «first_name» не поддерживается")
