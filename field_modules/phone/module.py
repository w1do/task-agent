"""Phone field module: strips formatting and normalizes to ``+<digits>``."""

from __future__ import annotations

import re
from typing import Any

_NON_DIGITS = re.compile(r"\D+")


def validate(value: Any, config: dict[str, Any]) -> str:
    if not isinstance(value, str):
        raise ValueError("телефон должен быть строкой")
    digits = _NON_DIGITS.sub("", value)
    if not digits:
        raise ValueError("телефон не содержит цифр")
    country_code = str((config or {}).get("default_country_code") or "7")
    if len(digits) == 11 and digits[0] == "8":
        digits = country_code + digits[1:]
    elif len(digits) == 10:
        digits = country_code + digits
    if not 10 <= len(digits) <= 15:
        raise ValueError("некорректная длина номера телефона")
    if digits[0] == "0":
        raise ValueError("некорректный код страны")
    return "+" + digits


def serialize(value: Any, config: dict[str, Any]) -> Any:
    return None if value is None else validate(value, config)


def deserialize(value: Any, config: dict[str, Any]) -> Any:
    return value


def migrate_value(old_type: str, new_type: str, value: Any) -> Any:
    if new_type != "phone":
        raise ValueError(f"модуль phone не умеет мигрировать в «{new_type}»")
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        raise ValueError("логическое значение не приводится к телефону")
    if isinstance(value, (int, float)):
        return str(value)
    raise ValueError(f"миграция из «{old_type}» в «phone» не поддерживается")
