"""Catalog scanner and runtime registry of field modules."""

from __future__ import annotations

import importlib.util
import inspect
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from ..config import CORE_VERSION
from ..errors import CrmError, ModuleRejected, ValidationError
from .jsonschema import validate_json_schema
from .manifest import ModuleManifest
from .semver import is_valid, satisfies

logger = logging.getLogger(__name__)


@dataclass
class FieldModule:
    name: str
    path: Path
    manifest: ModuleManifest | None = None
    module: Any = None
    status: str = "rejected"
    error: str | None = None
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
        }
        if self.manifest is not None:
            payload.update(self.manifest.model_dump())
        return payload


def _invoke(fn: Any, value: Any, config: dict[str, Any]) -> Any:
    """Call a module hook that accepts ``(value, config)`` or just ``(value)``."""
    try:
        parameters = [
            parameter
            for parameter in inspect.signature(fn).parameters.values()
            if parameter.kind in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        parameters = []
    return fn(value, config) if len(parameters) >= 2 else fn(value)


class ModuleRegistry:
    """Scans the field modules directory; rejected modules never break the rest."""

    def __init__(self, core_version: str = CORE_VERSION) -> None:
        self.core_version = core_version
        self._active: dict[str, FieldModule] = {}
        self._rejected: dict[str, FieldModule] = {}
        self.directory: Path | None = None

    def load(self, directory: Path) -> None:
        self._active.clear()
        self._rejected.clear()
        self.directory = Path(directory)
        if not self.directory.is_dir():
            logger.warning("Field modules directory is missing: %s", self.directory)
            return
        for child in sorted(self.directory.iterdir()):
            if not child.is_dir():
                continue
            module = self._load_one(child)
            if module.status == "active":
                self._active[module.name] = module
            else:
                self._rejected[module.name] = module
                logger.warning("Field module %s rejected: %s", module.name, module.error)

    def _load_one(self, path: Path) -> FieldModule:
        module = FieldModule(name=path.name, path=path)
        manifest_path = path / "manifest.json"
        if not manifest_path.is_file():
            module.error = "manifest.json отсутствует"
            return module
        try:
            raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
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
        if module.name in self._active:
            module.error = f"Дублирующееся имя модуля: {module.name}"
            return module

        module_path = path / "module.py"
        if module_path.is_file():
            try:
                module.module = self._import_module(manifest.name, module_path)
            except Exception as exc:  # noqa: BLE001 - any import error rejects the module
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
    def _import_module(name: str, path: Path) -> Any:
        spec = importlib.util.spec_from_file_location(f"crm_field_module_{name}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"не удалось загрузить {path}")
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        return loaded

    @staticmethod
    def _check_hooks(module: FieldModule) -> str | None:
        if module.module is None:
            return None
        for hook in ("serialize", "deserialize", "validate"):
            fn = getattr(module.module, hook, None)
            if fn is not None and not callable(fn):
                return f"hook {hook} должен быть функцией"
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
            except Exception as exc:  # noqa: BLE001 - broken migration rejects the module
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

    # -- value pipeline -------------------------------------------------
    def validate_value(self, name: str, value: Any, config: dict[str, Any]) -> Any:
        """Run schema + module validation and return the serialized value."""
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

    # -- migrations -----------------------------------------------------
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
            elif migration.from_version != "*" and source_version is None:
                continue
            if migration.to_version != "*" and target_version is not None:
                if not is_valid(target_version) or not satisfies(target_version, migration.to_version):
                    continue
            handler = target.migrations.get(migration.handler)
            if handler is not None:
                return handler
        return None

    @staticmethod
    def migrate_value(handler: Any, value: Any, config: dict[str, Any]) -> Any:
        try:
            return _invoke(handler, value, config)
        except CrmError:
            raise
        except Exception as exc:  # noqa: BLE001 - migration failures surface as validation errors
            raise ValidationError(
                f"Миграция значения не удалась: {exc}",
                details={"error": str(exc)},
            ) from exc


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
    except Exception as exc:  # noqa: BLE001 - module bugs must not leak as 500s
        raise ModuleRejected(
            f"Модуль поля «{module.name}» вернул ошибку: {exc}",
            details={"module": module.name, "error": str(exc)},
        ) from exc
