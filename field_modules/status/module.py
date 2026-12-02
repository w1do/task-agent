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
