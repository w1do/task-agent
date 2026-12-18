from __future__ import annotations

from typing import Any


def migrate_value(old_type: str, new_type: str, value: Any) -> Any:
    if new_type != "text":
        raise ValueError(f"модуль text не умеет мигрировать в «{new_type}»")
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        raise ValueError("логическое значение не приводится к тексту")
    if isinstance(value, (int, float)):
        return str(value)
    raise ValueError(f"миграция из «{old_type}» в «text» не поддерживается")

def ui_schema(config: dict[str, Any]) -> dict[str, Any]:
    if config.get("multiline"):
        return {"widget": "textarea"}
    return {"widget": "text"}
