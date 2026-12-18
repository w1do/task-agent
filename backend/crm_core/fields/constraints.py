from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

CORE_FIELD_SETTINGS: frozenset[str] = frozenset(
    {"unique", "default", "computed", "max_length", "indexed"},
)


class ExpressionError(ValueError):
    pass


@dataclass(frozen=True)
class Literal:
    value: Any


@dataclass(frozen=True)
class FieldRef:
    key: str


@dataclass(frozen=True)
class UnaryOp:
    operator: str
    operand: Expr


@dataclass(frozen=True)
class BinaryOp:
    operator: str
    left: Expr
    right: Expr


Expr = Literal | FieldRef | UnaryOp | BinaryOp


@dataclass(frozen=True)
class Token:
    kind: str
    value: Any


def is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def module_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        key: value
        for key, value in (config or {}).items()
        if key not in CORE_FIELD_SETTINGS
    }


def _tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    index = 0
    length = len(text)
    two_char = {"||"}
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        pair = text[index : index + 2]
        if pair in two_char or pair == "..":
            tokens.append(Token("op", "||" if pair == "||" else ".."))
            index += 2
            continue
        if char in "+-*/()&~":
            tokens.append(Token("op", char))
            index += 1
            continue
        if char.isdigit() or (char == "." and index + 1 < length and text[index + 1].isdigit()):
            start = index
            has_dot = False
            while index < length and (text[index].isdigit() or (text[index] == "." and not has_dot)):
                if text[index] == ".":
                    has_dot = True
                index += 1
            raw = text[start:index]
            try:
                value: Any = float(raw) if has_dot else int(raw)
            except ValueError as exc:
                raise ExpressionError(f"некорректное число «{raw}»") from exc
            tokens.append(Token("number", value))
            continue
        if char in {"'", '"'}:
            quote = char
            index += 1
            chunks: list[str] = []
            while index < length and text[index] != quote:
                if text[index] == "\\" and index + 1 < length:
                    chunks.append(text[index + 1])
                    index += 2
                    continue
                chunks.append(text[index])
                index += 1
            if index >= length:
                raise ExpressionError("незакрытая строка")
            index += 1
            tokens.append(Token("string", "".join(chunks)))
            continue
        if char == "{" or char.isalpha() or char == "_":
            if char == "{":
                end = text.find("}", index + 1)
                if end == -1:
                    raise ExpressionError("незакрытая ссылка на поле")
                name = text[index + 1 : end].strip()
                index = end + 1
            else:
                start = index
                while index < length and (text[index].isalnum() or text[index] == "_"):
                    index += 1
                name = text[start:index]
            if not name or not (name[0].isalpha() or name[0] == "_") or not all(
                part.isalnum() or part == "_" for part in name
            ):
                raise ExpressionError(f"некорректная ссылка на поле «{name}»")
            tokens.append(Token("field", name))
            continue
        raise ExpressionError(f"недопустимый символ «{char}»")
    tokens.append(Token("end", None))
    return tokens


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0

    def _peek(self) -> Token:
        return self.tokens[self.position]

    def _advance(self) -> Token:
        token = self.tokens[self.position]
        self.position += 1
        return token

    def parse(self) -> Expr:
        if self._peek().kind == "end":
            raise ExpressionError("пустое выражение")
        expression = self._parse_additive()
        if self._peek().kind != "end":
            raise ExpressionError(f"лишний элемент «{self._peek().value}»")
        return expression

    def _parse_additive(self) -> Expr:
        node = self._parse_multiplicative()
        while True:
            token = self._peek()
            if token.kind == "op" and token.value in {"+", "-", "&", "||", "..", "~"}:
                operator = str(self._advance().value)
                node = BinaryOp(operator, node, self._parse_multiplicative())
                continue
            if token.kind in {"field", "string", "number"} or (
                token.kind == "op" and token.value == "("
            ):
                node = BinaryOp("&", node, self._parse_multiplicative())
                continue
            return node

    def _parse_multiplicative(self) -> Expr:
        node = self._parse_unary()
        while self._peek().kind == "op" and self._peek().value in {"*", "/"}:
            operator = str(self._advance().value)
            node = BinaryOp(operator, node, self._parse_unary())
        return node

    def _parse_unary(self) -> Expr:
        if self._peek().kind == "op" and self._peek().value in {"+", "-", "&", "!"}:
            operator = str(self._advance().value)
            return UnaryOp(operator, self._parse_unary())
        return self._parse_primary()

    def _parse_primary(self) -> Expr:
        token = self._advance()
        if token.kind == "number":
            return Literal(token.value)
        if token.kind == "string":
            return _template_expression(str(token.value))
        if token.kind == "field":
            return FieldRef(str(token.value))
        if token.kind == "op" and token.value == "(":
            expression = self._parse_additive()
            closing = self._advance()
            if closing.kind != "op" or closing.value != ")":
                raise ExpressionError("ожидается закрывающая скобка")
            return expression
        raise ExpressionError(f"неожиданный элемент «{token.value}»")


def _template_expression(text: str) -> Expr:
    parts: list[Expr] = []
    index = 0
    length = len(text)
    while index < length:
        start = text.find("{", index)
        if start == -1:
            if index < length:
                parts.append(Literal(text[index:]))
            break
        end = text.find("}", start + 1)
        if end == -1:
            parts.append(Literal(text[index:]))
            break
        if start > index:
            parts.append(Literal(text[index:start]))
        name = text[start + 1 : end].strip()
        if name and (name[0].isalpha() or name[0] == "_") and all(
            part.isalnum() or part == "_" for part in name
        ):
            parts.append(FieldRef(name))
        else:
            parts.append(Literal(text[start : end + 1]))
        index = end + 1
    if not parts:
        return Literal("")
    node = parts[0]
    for part in parts[1:]:
        node = BinaryOp("&", node, part)
    return node


def parse_expression(text: str) -> Expr:
    if not isinstance(text, str) or not text.strip():
        raise ExpressionError("выражение не может быть пустым")
    if "{" in text and "}" in text:
        outside = re.sub(r"\{[^{}]*\}", "", text)
        if not outside.strip():
            return _template_expression(text)
    return _Parser(_tokenize(text)).parse()


def expression_fields(expression: Expr) -> set[str]:
    if isinstance(expression, FieldRef):
        return {expression.key}
    if isinstance(expression, UnaryOp):
        return expression_fields(expression.operand)
    if isinstance(expression, BinaryOp):
        return expression_fields(expression.left) | expression_fields(expression.right)
    return set()


def _number(value: Any, operator: str) -> float | int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        raw = value.strip().replace(" ", "").replace(",", ".")
        if not raw:
            return 0
        try:
            number = float(raw)
        except ValueError as exc:
            raise ExpressionError(
                f"значение «{value}» не является числом для операции «{operator}»",
            ) from exc
        return int(number) if number.is_integer() else number
    raise ExpressionError(f"значение {value!r} не является числом для операции «{operator}»")


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def evaluate_expression(expression: Expr, values: Mapping[str, Any]) -> Any:
    if isinstance(expression, Literal):
        return expression.value
    if isinstance(expression, FieldRef):
        return values.get(expression.key)
    if isinstance(expression, UnaryOp):
        operand = evaluate_expression(expression.operand, values)
        if expression.operator == "-":
            return -_number(operand, "-")
        if expression.operator == "+":
            return _number(operand, "+")
        if expression.operator == "!":
            return is_empty_value(operand)
        return _stringify(operand)
    left = evaluate_expression(expression.left, values)
    right = evaluate_expression(expression.right, values)
    operator = expression.operator
    if operator in {"&", "||", "..", "~"}:
        return _stringify(left) + _stringify(right)
    if operator == "+" and (
        isinstance(left, str)
        or isinstance(right, str)
        or isinstance(left, bool)
        or isinstance(right, bool)
    ):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)) and not (
            isinstance(left, bool) or isinstance(right, bool)
        ):
            return left + right
        if isinstance(left, str) and isinstance(right, str):
            return left + right
        if isinstance(left, str) or isinstance(right, str):
            return _stringify(left) + _stringify(right)
    numeric_left = _number(left, operator)
    numeric_right = _number(right, operator)
    if operator == "+":
        return numeric_left + numeric_right
    if operator == "-":
        return numeric_left - numeric_right
    if operator == "*":
        return numeric_left * numeric_right
    if operator == "/":
        if numeric_right == 0:
            raise ExpressionError("деление на ноль")
        result = numeric_left / numeric_right
        return int(result) if result.is_integer() else result
    raise ExpressionError(f"неизвестная операция «{operator}»")
