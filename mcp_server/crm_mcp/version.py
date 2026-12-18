from __future__ import annotations

import re

SERVER_VERSION = "0.1.0"
SUPPORTED_CORE = ">=0.1.0,<0.2.0"

_VERSION_RE = re.compile(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?$")
_CLAUSE_RE = re.compile(r"^(>=|<=|>|<|==|=)?\s*(\d+(?:\.\d+){0,2})$")


def parse_version(value: str) -> tuple[int, int, int] | None:
    match = _VERSION_RE.match(value.strip())
    if match is None:
        return None
    parts = [int(part) if part is not None else 0 for part in match.groups()]
    return parts[0], parts[1], parts[2]


def matches(version: str, spec: str = SUPPORTED_CORE) -> bool:
    parsed = parse_version(version)
    if parsed is None:
        return False
    for raw_clause in spec.split(","):
        clause = raw_clause.strip()
        if not clause:
            continue
        match = _CLAUSE_RE.match(clause)
        if match is None:
            return False
        operator = match.group(1) or "=="
        bound = parse_version(match.group(2))
        if bound is None:
            return False
        if operator in {"=", "=="} and parsed != bound:
            return False
        if operator == ">=" and parsed < bound:
            return False
        if operator == "<=" and parsed > bound:
            return False
        if operator == ">" and parsed <= bound:
            return False
        if operator == "<" and parsed >= bound:
            return False
    return True
