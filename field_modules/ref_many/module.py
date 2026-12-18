from __future__ import annotations

from typing import Any


def validate(value: Any, config: dict[str, Any]) -> list[int]:
    if not isinstance(value, list):
        raise ValueError("список ссылок должен быть массивом")
    result: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValueError("каждая ссылка должна быть целым идентификатором записи")
        if item < 1:
            raise ValueError("идентификатор записи должен быть положительным")
        if item not in result:
            result.append(item)
    return result


def serialize(value: Any, config: dict[str, Any]) -> Any:
    return value


def deserialize(value: Any, config: dict[str, Any]) -> Any:
    return value

def ui_schema(config: dict[str, Any]) -> dict[str, Any]:
    target = config.get("target") or config.get("target_collection")
    if isinstance(target, str) and target:
        return {"props": {"target": target}}
    return {}
