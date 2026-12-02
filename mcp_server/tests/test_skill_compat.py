"""Semver rules for skill packages: same major, and for major 0 also the same minor."""

from __future__ import annotations

import pytest

from crm_mcp.skill.compat import evaluate, same_major_or_minor


@pytest.mark.parametrize(
    ("version", "reference", "expected"),
    [
        ("0.1.0", "0.1.0", True),
        ("0.1.9", "0.1.0", True),
        ("0.1.0", "0.2.0", False),
        ("0.2.0", "0.1.0", False),
        ("1.2.0", "1.9.0", True),
        ("1.2.0", "2.0.0", False),
        ("2.0.0", "1.9.0", False),
        ("1.0.0", "1.0.1", True),
        ("oops", "0.1.0", False),
        ("0.1.0", "oops", False),
    ],
)
def test_same_major_or_minor(version, reference, expected):
    assert same_major_or_minor(version, reference) is expected


def test_evaluate_checks_skill_and_core():
    report = evaluate(
        "0.1.0",
        "0.1.0",
        live_core_version="0.1.0",
        server_version="0.1.0",
        supported_core=">=0.1.0,<0.2.0",
    )
    assert report.compatible is True
    assert report.details == {"skill": "0.1.0", "server": "0.1.0", "core": "0.1.0"}

    mismatch = evaluate(
        "0.2.0",
        "0.1.0",
        live_core_version="0.1.0",
        server_version="0.1.0",
        supported_core=">=0.1.0,<0.2.0",
    )
    assert mismatch.compatible is False
    assert mismatch.skill_compatible is False
    assert mismatch.core_compatible is True

    unsupported_core = evaluate(
        "0.1.0",
        "0.2.0",
        live_core_version="0.2.0",
        server_version="0.1.0",
        supported_core=">=0.1.0,<0.2.0",
    )
    assert unsupported_core.compatible is False
    assert unsupported_core.core_compatible is False
