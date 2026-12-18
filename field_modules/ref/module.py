from __future__ import annotations

from typing import Any


def validate(value: Any, config: dict[str, Any]) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("ссылка должна быть целым идентификатором записи")
    if value < 1:
        raise ValueError("идентификатор записи должен быть положительным")
    return value


def serialize(value: Any, config: dict[str, Any]) -> Any:
    return value


def deserialize(value: Any, config: dict[str, Any]) -> Any:
    return value

def ui_schema(config: dict[str, Any]) -> dict[str, Any]:
    target = config.get("target") or config.get("target_collection")
    if isinstance(target, str) and target:
        return {"props": {"target": target}}
    return {}
