"""Small JSON Schema subset used to validate module configs and field values."""

from __future__ import annotations

import re
from typing import Any

_TYPE_MAP: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
    "null": (type(None),),
}


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    types = _TYPE_MAP.get(expected)
    if types is None:
        return True
    return isinstance(value, types)


def validate_json_schema(
    instance: Any,
    schema: dict[str, Any] | None,
    *,
    path: str = "$",
) -> list[str]:
    """Return human-readable validation errors for the supported subset."""
    errors: list[str] = []
    if not isinstance(schema, dict) or not schema:
        return errors

    expected_type = schema.get("type")
    if expected_type is not None:
        expected = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(_matches_type(instance, item) for item in expected):
            return [f"{path}: ожидается тип {'/'.join(expected)}"]

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: ожидается значение {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: значение должно быть одним из {schema['enum']!r}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: минимальная длина {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: максимальная длина {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: значение не соответствует шаблону")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: значение меньше минимума {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: значение больше максимума {schema['maximum']}")

    if isinstance(instance, dict):
        for required_key in schema.get("required", []):
            if required_key not in instance:
                errors.append(f"{path}: обязательное свойство {required_key!r}")
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                errors.extend(validate_json_schema(value, properties[key], path=f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: неизвестное свойство {key!r}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: минимум {schema['minItems']} элементов")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: максимум {schema['maxItems']} элементов")
        items = schema.get("items")
        if isinstance(items, dict):
            for index, value in enumerate(instance):
                errors.extend(validate_json_schema(value, items, path=f"{path}[{index}]"))

    if "allOf" in schema:
        for sub_schema in schema["allOf"]:
            errors.extend(validate_json_schema(instance, sub_schema, path=path))
    if "anyOf" in schema:
        if not any(not validate_json_schema(instance, sub, path=path) for sub in schema["anyOf"]):
            errors.append(f"{path}: значение не соответствует ни одному варианту")
    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not validate_json_schema(instance, sub, path=path))
        if matches != 1:
            errors.append(f"{path}: значение должно соответствовать ровно одному варианту")

    return errors
