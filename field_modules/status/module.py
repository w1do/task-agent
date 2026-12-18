"""Status field module: value must be one of the configured options."""

from __future__ import annotations

from typing import Any


def validate(value: Any, config: dict[str, Any]) -> str:
    options = config.get("options") or []
    allowed = [str(option["value"]) for option in options if isinstance(option, dict) and "value" in option]
    if not allowed:
        raise ValueError("в конфигурации поля не заданы варианты статуса")
    if not isinstance(value, str):
        raise ValueError("статус должен быть строкой")
    if value not in allowed:
        raise ValueError(f"недопустимый статус «{value}», допустимые: {', '.join(allowed)}")
    return value


def migrate_value(old_type: str, new_type: str, value: Any) -> Any:
    if new_type != "status":
        raise ValueError(f"модуль status не умеет мигрировать в «{new_type}»")
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        raise ValueError("логическое значение не приводится к статусу")
    if isinstance(value, (int, float)):
        return str(value)
    raise ValueError(f"миграция из «{old_type}» в «status» не поддерживается")

def ui_schema(config: dict[str, Any]) -> dict[str, Any]:
    options = config.get("options") or []
    normalized = [
        dict(option)
        for option in options
        if isinstance(option, dict) and "value" in option
    ]
    return {"props": {"options": normalized}}
