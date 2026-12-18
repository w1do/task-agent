"""Number field module: coerces strings and applies min/max constraints."""

from __future__ import annotations

from typing import Any


def _to_number(value: Any) -> int | float:
    if isinstance(value, bool):
        raise ValueError("ожидается число, а не логическое значение")
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip().replace(" ", "").replace(",", ".")
        if not text:
            raise ValueError("пустое значение")
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"«{value}» не является числом") from exc
    raise ValueError("ожидается число")


def validate(value: Any, config: dict[str, Any]) -> int | float:
    number = _to_number(value)
    if config.get("integer"):
        if float(number) != int(number):
            raise ValueError("ожидается целое число")
        number = int(number)
    else:
        number = int(number) if float(number).is_integer() else float(number)
    if config.get("min") is not None and number < config["min"]:
        raise ValueError(f"значение меньше минимума {config['min']}")
    if config.get("max") is not None and number > config["max"]:
        raise ValueError(f"значение больше максимума {config['max']}")
    return number


def serialize(value: Any, config: dict[str, Any]) -> Any:
    return value


def migrate_from_text(value: Any, config: dict[str, Any]) -> Any:
    """Best-effort conversion of a text value produced by the ``text`` module."""
    if value is None or value == "":
        return None
    try:
        number = float(str(value).strip().replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def migrate_value(old_type: str, new_type: str, value: Any) -> Any:
    if new_type != "number":
        raise ValueError(f"модуль number не умеет мигрировать в «{new_type}»")
    if value is None or value == "":
        return None
    if old_type == "number":
        return value
    if old_type not in {"text", "status", "phone", "first_name", "last_name"}:
        raise ValueError(f"миграция из «{old_type}» в «number» не поддерживается")
    if isinstance(value, bool):
        raise ValueError("ожидается число, а не логическое значение")
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return _to_number(value)
    raise ValueError("ожидается число")
