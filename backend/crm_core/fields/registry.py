from __future__ import annotations

import ast
import builtins
import hashlib
import inspect
import json
import logging
import types
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from ..config import CORE_VERSION
from ..errors import CrmError, ModuleRejected, ValidationError
from .jsonschema import validate_json_schema
from .manifest import ModuleManifest, UiSchema
from .semver import is_valid, satisfies

logger = logging.getLogger(__name__)

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "typing",
        "re",
        "math",
        "datetime",
        "decimal",
        "json",
        "unicodedata",
        "string",
        "collections",
        "functools",
        "itertools",
        "statistics",
        "numbers",
        "enum",
        "dataclasses",
    },
)

FORBIDDEN_NAMES = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "memoryview",
        "help",
        "exit",
        "quit",
    },
)

SAFE_BUILTINS = (
    "abs",
    "all",
    "any",
    "ascii",
    "bin",
    "bool",
    "bytearray",
    "bytes",
    "callable",
    "chr",
    "complex",
    "dict",
    "divmod",
    "enumerate",
    "filter",
    "float",
    "format",
    "frozenset",
    "hash",
    "hex",
    "int",
    "isinstance",
    "issubclass",
    "iter",
    "len",
    "list",
    "map",
    "max",
    "min",
    "next",
    "oct",
    "ord",
    "pow",
    "range",
    "repr",
    "reversed",
    "round",
    "set",
    "slice",
    "sorted",
    "str",
    "sum",
    "tuple",
    "zip",
    "ArithmeticError",
    "AssertionError",
    "AttributeError",
    "Exception",
    "IndexError",
    "KeyError",
    "LookupError",
    "RuntimeError",
    "StopIteration",
    "TypeError",
    "ValueError",
    "ZeroDivisionError",
)


def validate_module_source(source: str, *, filename: str = "<module>") -> str | None:
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return f"Синтаксическая ошибка module.py: {exc}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return f"Запрещён импорт модуля «{alias.name}»"
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                return "Относительные импорты в module.py запрещены"
            module_name = node.module or ""
            root = module_name.split(".")[0]
            if root not in ALLOWED_IMPORTS:
                return f"Запрещён импорт модуля «{module_name}»"
            if any(alias.name == "*" for alias in node.names):
                return "Импорт звёздочкой в module.py запрещён"
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return f"Доступ к служебному атрибуту «{node.attr}» запрещён"
        elif isinstance(node, ast.Name) and (
            node.id in FORBIDDEN_NAMES
            or (node.id.startswith("__") and node.id.endswith("__"))
        ):
            return f"Обращение к «{node.id}» в module.py запрещено"
    return None


def _safe_import(
    name: str,
    globals: dict[str, Any] | None = None,
    locals: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] | list[str] = (),
    level: int = 0,
) -> Any:
    del locals
    if level != 0:
        raise ImportError("Относительные импорты запрещены")
    root = name.split(".")[0]
    if root not in ALLOWED_IMPORTS:
        raise ImportError(f"Импорт модуля «{name}» запрещён")
    return builtins.__import__(name, globals, None, fromlist, level)


def _safe_builtins() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in SAFE_BUILTINS:
        if hasattr(builtins, name):
            result[name] = getattr(builtins, name)
    result["__import__"] = _safe_import
    return result


@dataclass
class FieldModule:
    name: str
    path: Path
    manifest: ModuleManifest | None = None
    module: Any = None
    status: str = "rejected"
    error: str | None = None
    sha256: str | None = None
    manifest_sha256: str | None = None
    migrations: dict[str, Any] = field(default_factory=dict)

    @property
    def version(self) -> str:
        return self.manifest.version if self.manifest else ""

    @property
    def title(self) -> str:
        return self.manifest.title if self.manifest else self.name

    def describe(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "status": self.status,
            "error": self.error,
            "path": str(self.path),
            "sha256": self.sha256,
            "manifest_sha256": self.manifest_sha256,
        }
        if self.manifest is not None:
            payload.update(self.manifest.model_dump())
        return payload


def _invoke(fn: Any, value: Any, config: dict[str, Any]) -> Any:
    try:
        parameters = [
            parameter
            for parameter in inspect.signature(fn).parameters.values()
            if parameter.kind in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        parameters = []
    return fn(value, config) if len(parameters) >= 2 else fn(value)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ModuleRegistry:
    def __init__(self, core_version: str = CORE_VERSION) -> None:
        self.core_version = core_version
        self._active: dict[str, FieldModule] = {}
        self._rejected: dict[str, FieldModule] = {}
        self.directory: Path | None = None

    def load(
        self,
        directory: Path,
        *,
        trusted_hashes: Mapping[str, tuple[str, str]] | None = None,
        allowed_roots: Sequence[Path] | None = None,
    ) -> None:
        self._active.clear()
        self._rejected.clear()
        self.directory = Path(directory)
        if not self.directory.is_dir():
            logger.warning("Field modules directory is missing: %s", self.directory)
            return
        for child in sorted(self.directory.iterdir()):
            if not child.is_dir():
                continue
            module = self._load_one(child, trusted_hashes or {}, allowed_roots)
            if module.status == "active":
                self._active[module.name] = module
            else:
                self._rejected[module.name] = module
                logger.warning("Field module %s rejected: %s", module.name, module.error)

    def inspect_module_dir(
        self,
        path: Path,
        *,
        allowed_roots: Sequence[Path] | None = None,
    ) -> FieldModule:
        module = FieldModule(name=path.name, path=path)
        if not self._path_allowed(path, allowed_roots):
            module.error = "Путь модуля вне allowlist"
            return module
        metadata = self._read_metadata(module)
        if metadata is not None:
            return metadata
        module.status = "active"
        return module

    def scan_candidates(
        self,
        directory: Path,
        *,
        allowed_roots: Sequence[Path] | None = None,
    ) -> list[FieldModule]:
        root = Path(directory)
        if not root.is_dir():
            return []
        candidates: list[FieldModule] = []
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            module = self.inspect_module_dir(child, allowed_roots=allowed_roots)
            if module.status == "active":
                candidates.append(module)
        return candidates

    @staticmethod
    def _path_allowed(path: Path, allowed_roots: Sequence[Path] | None) -> bool:
        if not allowed_roots:
            return True
        resolved = path.resolve()
        for root in allowed_roots:
            try:
                resolved.relative_to(root.resolve())
            except ValueError:
                continue
            return True
        return False

    def _read_metadata(self, module: FieldModule) -> FieldModule | None:
        path = module.path
        manifest_path = path / "manifest.json"
        if not manifest_path.is_file():
            module.error = "manifest.json отсутствует"
            return module
        manifest_bytes = manifest_path.read_bytes()
        module.manifest_sha256 = _sha256_bytes(manifest_bytes)
        try:
            raw_manifest = json.loads(manifest_bytes.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            module.error = f"manifest.json не является валидным JSON: {exc}"
            return module
        try:
            manifest = ModuleManifest.model_validate(raw_manifest)
        except PydanticValidationError as exc:
            module.error = f"Невалидный манифест: {exc.errors(include_url=False)}"
            return module
        module.name = manifest.name
        module.manifest = manifest
        if not manifest.is_core_compatible(self.core_version):
            module.error = (
                f"Модуль несовместим с ядром {self.core_version}: core_compat={manifest.core_compat}"
            )
            return module
        module_path = path / "module.py"
        if module_path.is_file():
            source_bytes = module_path.read_bytes()
            module.sha256 = _sha256_bytes(source_bytes)
            try:
                source = source_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                module.error = f"module.py не в UTF-8: {exc}"
                return module
            source_error = validate_module_source(source, filename=str(module_path))
            if source_error is not None:
                module.error = source_error
                return module
        return None

    def _load_one(
        self,
        path: Path,
        trusted_hashes: Mapping[str, tuple[str, str]],
        allowed_roots: Sequence[Path] | None,
    ) -> FieldModule:
        module = FieldModule(name=path.name, path=path)
        if not self._path_allowed(path, allowed_roots):
            module.error = "Путь модуля вне allowlist"
            return module
        metadata_error = self._read_metadata(module)
        if metadata_error is not None:
            return metadata_error
        assert module.manifest is not None
        if module.name in self._active:
            module.error = f"Дублирующееся имя модуля: {module.name}"
            return module
        module_path = path / "module.py"
        if module_path.is_file():
            trusted = trusted_hashes.get(module.name)
            if trusted is None or trusted != (module.sha256, module.manifest_sha256):
                module.status = "untrusted_changed"
                module.error = (
                    "Модуль не доверен: требуется подтверждение POST /api/modules/"
                    f"{module.name}/trust"
                )
                return module
            source = module_path.read_text(encoding="utf-8")
            try:
                module.module = self._exec_module(module.name, source, module_path)
            except Exception as exc:
                module.error = f"Ошибка импорта module.py: {exc}"
                return module
        error = self._check_hooks(module)
        if error is not None:
            module.error = error
            return module
        error = self._check_migrations(module)
        if error is not None:
            module.error = error
            return module
        module.status = "active"
        module.error = None
        return module

    @staticmethod
    def _exec_module(name: str, source: str, path: Path) -> Any:
        loaded = types.ModuleType(f"crm_field_module_{name}")
        loaded.__file__ = str(path)
        loaded.__dict__["__builtins__"] = _safe_builtins()
        code = compile(source, str(path), "exec")
        exec(code, loaded.__dict__)
        return loaded

    @staticmethod
    def _check_hooks(module: FieldModule) -> str | None:
        if module.module is None:
            return None
        for hook in ("serialize", "deserialize", "validate", "migrate_value", "ui_schema"):
            fn = getattr(module.module, hook, None)
            if fn is not None and not callable(fn):
                return f"hook {hook} должен быть функцией"
        ui_hook = getattr(module.module, "ui_schema", None)
        if callable(ui_hook):
            try:
                dynamic = ui_hook({})
            except Exception:
                dynamic = None
            if dynamic is not None:
                if not isinstance(dynamic, dict):
                    return "hook ui_schema должен возвращать объект"
                error = _validate_ui_schema(module, dynamic)
                if error is not None:
                    return error
        return None

    @staticmethod
    def _check_migrations(module: FieldModule) -> str | None:
        assert module.manifest is not None
        for migration in module.manifest.migrations:
            if module.module is None:
                return f"миграция {migration.handler} объявлена, но module.py отсутствует"
            handler = getattr(module.module, migration.handler, None)
            if not callable(handler):
                return f"module.py не содержит функцию миграции {migration.handler}"
            try:
                _invoke(handler, None, {})
            except Exception as exc:
                return f"миграция {migration.handler} падает: {exc}"
            module.migrations[migration.handler] = handler
        return None

    def get(self, name: str) -> FieldModule | None:
        return self._active.get(name) or self._rejected.get(name)

    def require(self, name: str) -> FieldModule:
        module = self._active.get(name)
        if module is not None:
            return module
        rejected = self._rejected.get(name)
        message = f"Тип поля «{name}» недоступен"
        details: dict[str, Any] = {"module": name}
        if rejected is not None:
            message = f"Модуль поля «{name}» отклонён"
            details["error"] = rejected.error
        raise ModuleRejected(message, details=details)

    def is_active(self, name: str) -> bool:
        return name in self._active

    def active_modules(self) -> list[FieldModule]:
        return [self._active[name] for name in sorted(self._active)]

    def all_modules(self) -> list[FieldModule]:
        return self.active_modules() + [self._rejected[name] for name in sorted(self._rejected)]

    def ui_schema(self, name: str, config: dict[str, Any]) -> dict[str, Any]:
        module = self._active.get(name) or self._rejected.get(name)
        if module is None or module.manifest is None:
            return {}
        manifest_schema = module.manifest.ui_schema
        base = manifest_schema.model_dump() if manifest_schema is not None else {}
        if module.status != "active" or module.module is None:
            return base
        hook = getattr(module.module, "ui_schema", None)
        if not callable(hook):
            return base
        try:
            dynamic = hook(dict(config or {}))
        except Exception:
            return base
        if not isinstance(dynamic, dict):
            return base
        merged = _merge_ui_schema(base, dynamic)
        try:
            return UiSchema.model_validate(merged).model_dump()
        except PydanticValidationError:
            return base

    def validate_value(self, name: str, value: Any, config: dict[str, Any]) -> Any:
        module = self.require(name)
        assert module.manifest is not None
        schema_errors = validate_json_schema(value, module.manifest.value_schema)
        if schema_errors:
            raise ValidationError(
                "Значение не соответствует схеме поля",
                details={"module": name, "errors": schema_errors},
            )
        normalized = value
        if module.module is not None and hasattr(module.module, "validate"):
            normalized = _call_hook(module, "validate", value, config)
        if _has_hook(module, "serialize"):
            return _call_hook(module, "serialize", normalized, config)
        return normalized

    def serialize(self, name: str, value: Any, config: dict[str, Any]) -> Any:
        module = self.require(name)
        return _call_hook(module, "serialize", value, config) if _has_hook(module, "serialize") else value

    def deserialize(self, name: str, value: Any, config: dict[str, Any]) -> Any:
        module = self.require(name)
        return _call_hook(module, "deserialize", value, config) if _has_hook(module, "deserialize") else value

    def resolve_migration(
        self,
        source_module: str,
        target_module: str,
        *,
        source_version: str | None = None,
        target_version: str | None = None,
    ) -> Any | None:
        target = self.get(target_module)
        if target is None or target.status != "active" or target.manifest is None:
            return None
        for migration in target.manifest.migrations:
            declared_source = migration.from_module or target.manifest.name
            if declared_source != source_module:
                continue
            if migration.from_version != "*" and source_version is not None:
                if not is_valid(source_version) or not satisfies(source_version, migration.from_version):
                    continue
            if migration.from_version != "*" and source_version is None:
                continue
            if migration.to_version != "*" and target_version is not None:
                if not is_valid(target_version) or not satisfies(target_version, migration.to_version):
                    continue
            handler = target.migrations.get(migration.handler)
            if handler is not None:
                return handler
        return None

    def resolve_value_migration(self, source_module: str, target_module: str) -> Any | None:
        target = self.get(target_module)
        if target is None or target.status != "active" or target.manifest is None:
            return None
        migrate = (
            getattr(target.module, "migrate_value", None)
            if target.module is not None
            else None
        )
        if callable(migrate):

            def _migrate(value: Any, _config: dict[str, Any]) -> Any:
                return migrate(source_module, target_module, value)

            return _migrate
        return self.resolve_migration(source_module, target_module)

    @staticmethod
    def migrate_value(handler: Any, value: Any, config: dict[str, Any]) -> Any:
        try:
            return _invoke(handler, value, config)
        except CrmError:
            raise
        except Exception as exc:
            raise ValidationError(
                f"Миграция значения не удалась: {exc}",
                details={"error": str(exc)},
            ) from exc


def _merge_ui_schema(base: dict[str, Any], dynamic: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = dict(base)
    for key, value in dynamic.items():
        if key == "props" and isinstance(value, Mapping) and isinstance(merged.get("props"), Mapping):
            merged["props"] = {**dict(merged["props"]), **dict(value)}
        else:
            merged[key] = value
    return merged


def _validate_ui_schema(module: FieldModule, dynamic: Mapping[str, Any]) -> str | None:
    if module.manifest is None:
        return None
    base = (
        module.manifest.ui_schema.model_dump()
        if module.manifest.ui_schema is not None
        else {}
    )
    merged = _merge_ui_schema(base, dynamic)
    try:
        UiSchema.model_validate(merged)
    except PydanticValidationError as exc:
        errors = exc.errors(include_url=False)
        return f"hook ui_schema вернул невалидную схему: {errors}"
    return None


def _has_hook(module: FieldModule, hook: str) -> bool:
    return module.module is not None and callable(getattr(module.module, hook, None))


def _call_hook(module: FieldModule, hook: str, value: Any, config: dict[str, Any]) -> Any:
    fn = getattr(module.module, hook)
    try:
        return _invoke(fn, value, config)
    except CrmError:
        raise
    except ValueError as exc:
        raise ValidationError(
            f"Модуль поля «{module.name}» отклонил значение: {exc}",
            details={"module": module.name, "reason": str(exc)},
        ) from exc
    except Exception as exc:
        raise ModuleRejected(
            f"Модуль поля «{module.name}» вернул ошибку: {exc}",
            details={"module": module.name, "error": str(exc)},
        ) from exc
