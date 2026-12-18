from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

CRM_CORE_DIR = Path(__file__).resolve().parents[1] / "crm_core"
CRM_DOMAIN_DIR = Path(__file__).resolve().parents[1] / "crm_domain"
SOURCE_DIRS = (CRM_CORE_DIR, CRM_DOMAIN_DIR)
ALLOWED_COMMENT = re.compile(r"^#\s*(noqa\b|type:\s*ignore\b)")


def _python_files() -> list[Path]:
    return sorted(path for directory in SOURCE_DIRS for path in directory.rglob("*.py"))


def _docstring_nodes(tree: ast.AST) -> list[ast.Expr]:
    found: list[ast.Expr] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.body:
            continue
        first = node.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.append(first)
    return found


def test_crm_core_has_no_docstrings() -> None:
    violations: list[str] = []
    for path in _python_files():
        tree = ast.parse(path.read_text())
        for node in _docstring_nodes(tree):
            violations.append(f"{path}:{node.lineno}")
    assert violations == []


def test_crm_core_has_no_comments_except_directives() -> None:
    violations: list[str] = []
    for path in _python_files():
        source = path.read_text()
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type != tokenize.COMMENT:
                continue
            if token.start[0] == 1 and token.string.startswith("#!"):
                continue
            if ALLOWED_COMMENT.match(token.string):
                continue
            violations.append(f"{path}:{token.start[0]}: {token.string}")
    assert violations == []
