from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from pydantic import SecretStr
from structlog.typing import EventDict, Processor, WrappedLogger

from .config import Settings

SECRET_KEY_MARKERS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
)
MASKED_VALUE = "***"

_registered_secret_values: tuple[str, ...] = ()


def register_secret_values(settings: Settings) -> None:
    global _registered_secret_values
    values = {
        settings.secret_key.get_secret_value(),
        settings.superadmin_password.get_secret_value(),
        settings.mcp_api_key.get_secret_value(),
    }
    if settings.backup_encryption_key is not None:
        values.add(settings.backup_encryption_key.get_secret_value())
    _registered_secret_values = tuple(
        sorted((value for value in values if len(value) >= 4), key=len, reverse=True)
    )


def _mask_text(value: str) -> str:
    masked = value
    for secret in _registered_secret_values:
        masked = masked.replace(secret, MASKED_VALUE)
    return masked


def _is_sensitive_key(key: object) -> bool:
    normalized = str(key).lower()
    return any(marker in normalized for marker in SECRET_KEY_MARKERS)


def _mask_value(value: Any) -> Any:
    if isinstance(value, SecretStr):
        return MASKED_VALUE
    if isinstance(value, str):
        return _mask_text(value)
    if isinstance(value, dict):
        return {
            key: MASKED_VALUE if _is_sensitive_key(key) else _mask_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_mask_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_mask_value(item) for item in value)
    if isinstance(value, BaseException):
        return _mask_text(str(value))
    return value


def mask_secrets(_logger: WrappedLogger, _method_name: str, event_dict: EventDict) -> EventDict:
    return {
        key: MASKED_VALUE if _is_sensitive_key(key) else _mask_value(value)
        for key, value in event_dict.items()
    }


def _resolve_log_level(level_name: str) -> int:
    return logging.getLevelNamesMapping().get(level_name.upper(), logging.INFO)


def _enable_application_loggers() -> None:
    for logger_name, logger_object in logging.Logger.manager.loggerDict.items():
        if not isinstance(logger_object, logging.Logger):
            continue
        if (
            logger_name == "crm_core"
            or logger_name.startswith("crm_core.")
            or logger_name.startswith("uvicorn")
        ):
            logger_object.disabled = False


def configure_logging(settings: Settings) -> None:
    register_secret_values(settings)
    level = _resolve_log_level(settings.log_level)
    _enable_application_loggers()
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
        mask_secrets,
    ]
    renderer: Processor
    if settings.log_json:
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)
    else:
        renderer = structlog.dev.ConsoleRenderer()
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )
    stream = sys.stderr if settings.log_stream == "stderr" else sys.stdout
    handler = logging.StreamHandler(stream)
    handler.setFormatter(formatter)
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def current_request_id() -> str | None:
    value = structlog.contextvars.get_contextvars().get("request_id")
    return value if isinstance(value, str) else None


def current_trace_id() -> str | None:
    value = structlog.contextvars.get_contextvars().get("trace_id")
    return value if isinstance(value, str) else None
