"""Unit tests for the supported core version range."""

from __future__ import annotations

import pytest

from crm_mcp.version import SUPPORTED_CORE, matches, parse_version


def test_parse_version():
    assert parse_version("0.1.0") == (0, 1, 0)
    assert parse_version("1.2") == (1, 2, 0)
    assert parse_version(" 0.1 ") == (0, 1, 0)
    assert parse_version("oops") is None


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("0.1.0", True),
        ("0.1.9", True),
        ("0.2.0", False),
        ("0.0.9", False),
        ("1.0.0", False),
        ("garbage", False),
    ],
)
def test_matches_supported_range(version, expected):
    assert matches(version, SUPPORTED_CORE) is expected


def test_matches_exact_and_invalid_spec():
    assert matches("0.1.0", "==0.1.0") is True
    assert matches("0.1.1", "==0.1.0") is False
    assert matches("0.1.0", "not-a-spec") is False
