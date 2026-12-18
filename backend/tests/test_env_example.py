from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = ROOT / ".env.example"
CONFIG_FILES = (
    ROOT / "backend" / "crm_core" / "config.py",
    ROOT / "mcp_server" / "crm_mcp" / "config.py",
)
ENV_KEY = re.compile(r"^\s*#?\s*(CRM_[A-Z0-9_]+)\s*=", re.MULTILINE)
COMPOSE_ONLY = frozenset({"CRM_DOMAIN", "CRM_MCP_DOMAIN"})


def env_names_from_config(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "validation_alias":
                continue
            value = keyword.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                names.add(value.value)
            elif isinstance(value, ast.Call):
                for argument in value.args:
                    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                        names.add(argument.value)
    return {name for name in names if name.startswith("CRM_")}


def test_env_example_matches_settings() -> None:
    example = set(ENV_KEY.findall(ENV_EXAMPLE.read_text(encoding="utf-8")))
    settings: set[str] = set()
    for path in CONFIG_FILES:
        settings |= env_names_from_config(path)
    assert "CRM_SECRET_KEY" in settings
    assert "CRM_MCP_API_KEY" in settings
    missing = sorted(settings - example)
    assert not missing, f"переменные Settings отсутствуют в .env.example: {missing}"
    extra = example - settings
    assert extra <= COMPOSE_ONLY, f"в .env.example есть лишние переменные: {sorted(extra - COMPOSE_ONLY)}"
    assert COMPOSE_ONLY <= example, f"в .env.example нет переменных compose: {sorted(COMPOSE_ONLY - example)}"
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for name in sorted(COMPOSE_ONLY):
        assert f"${{{name}" in compose, f"{name} не используется в docker-compose.yml"
