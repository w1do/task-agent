"""Requisites field module: validates INN/KPP/OGRN/bank/BIC/account fields."""

from __future__ import annotations

import re
from typing import Any

_DIGITS = re.compile(r"\D+")

_DIGIT_FIELDS: dict[str, tuple[int, int]] = {
    "inn": (10, 12),
    "kpp": (9, 9),
    "ogrn": (13, 15),
    "bik": (9, 9),
    "account": (20, 20),
    "corr_account": (20, 20),
}
_TEXT_FIELDS: dict[str, int] = {"bank": 200, "address": 300}


def validate(value: Any, config: dict[str, Any]) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("реквизиты должны быть объектом")
    cleaned: dict[str, str] = {}
    for key, raw in value.items():
        if key in _DIGIT_FIELDS:
            if raw in (None, ""):
                continue
            digits = _DIGITS.sub("", str(raw))
            low, high = _DIGIT_FIELDS[key]
            if not low <= len(digits) <= high:
                raise ValueError(f"«{key}» должен содержать от {low} до {high} цифр")
            cleaned[key] = digits
        elif key in _TEXT_FIELDS:
            if raw in (None, ""):
                continue
            text = str(raw).strip()
            if len(text) > _TEXT_FIELDS[key]:
                raise ValueError(f"«{key}» длиннее {_TEXT_FIELDS[key]} символов")
            cleaned[key] = text
        else:
            raise ValueError(f"неизвестный реквизит «{key}»")
    return cleaned


def serialize(value: Any, config: dict[str, Any]) -> Any:
    return value


def deserialize(value: Any, config: dict[str, Any]) -> Any:
    return value
