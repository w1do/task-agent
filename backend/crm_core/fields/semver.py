"""Minimal semver parsing and range matching (no third-party dependency)."""

from __future__ import annotations

import re

_VERSION_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$",
)
_COMPARATOR_RE = re.compile(r"^(>=|<=|>|<|==|=|\^|~)?\s*(\S+)$")
_WILDCARD_PARTS = {"x", "X", "*"}


def parse(version: str) -> tuple[int, int, int]:
    match = _VERSION_RE.match(version.strip())
    if match is None:
        raise ValueError(f"Некорректная semver-версия: {version!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def is_valid(version: str) -> bool:
    try:
        parse(version)
    except ValueError:
        return False
    return True


def compare(left: str, right: str) -> int:
    lv, rv = parse(left), parse(right)
    return (lv > rv) - (lv < rv)


def _parse_pattern(pattern: str) -> tuple[int | None, int | None, int | None]:
    parts = pattern.split(".")
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"Некорректный диапазон версии: {pattern!r}")
    parsed: list[int | None] = []
    for part in parts:
        if part in _WILDCARD_PARTS:
            parsed.append(None)
        elif part.isdigit():
            parsed.append(int(part))
        else:
            raise ValueError(f"Некорректный диапазон версии: {pattern!r}")
    while len(parsed) < 3:
        parsed.append(None)
    return parsed[0], parsed[1], parsed[2]


def _match_pattern(version: tuple[int, int, int], pattern: str) -> bool:
    major, minor, patch = _parse_pattern(pattern)
    if major is not None and version[0] != major:
        return False
    if minor is not None and version[1] != minor:
        return False
    if patch is not None and version[2] != patch:
        return False
    return True


def _matches_token(version: tuple[int, int, int], token: str) -> bool:
    if token in _WILDCARD_PARTS:
        return True
    match = _COMPARATOR_RE.match(token)
    if match is None:
        raise ValueError(f"Некорректный компаратор версии: {token!r}")
    op, pattern = match.group(1), match.group(2)
    if op in (None, "=", "=="):
        if any(part in _WILDCARD_PARTS for part in pattern.split(".")):
            return _match_pattern(version, pattern)
        return version == parse(pattern)
    lower = parse(pattern)
    if op == ">=":
        return version >= lower
    if op == ">":
        return version > lower
    if op == "<=":
        return version <= lower
    if op == "<":
        return version < lower
    if op == "^":
        if lower[0] > 0:
            upper = (lower[0] + 1, 0, 0)
        elif lower[1] > 0:
            upper = (0, lower[1] + 1, 0)
        else:
            upper = (0, 0, lower[2] + 1)
        return lower <= version < upper
    if op == "~":
        return lower <= version < (lower[0], lower[1] + 1, 0)
    raise ValueError(f"Некорректный компаратор версии: {token!r}")


def is_valid_range(spec: str) -> bool:
    try:
        satisfies("0.0.0", spec)
    except ValueError:
        return False
    return True


def satisfies(version: str, spec: str) -> bool:
    """Check ``version`` against a range such as ``>=0.1.0 <1.0.0`` or ``^0.1.0``."""
    parsed = parse(version)
    cleaned = spec.strip()
    if cleaned in {"", "*"}:
        return True
    alternatives = [alt for alt in cleaned.split("||") if alt.strip()]
    if not alternatives:
        raise ValueError(f"Некорректный диапазон версии: {spec!r}")
    for alternative in alternatives:
        tokens = [token for token in re.split(r"[,\s]+", alternative.strip()) if token]
        if tokens and all(_matches_token(parsed, token) for token in tokens):
            return True
    return False
