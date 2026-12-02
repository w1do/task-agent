"""Structured application errors.

Every API error is rendered as ``{"error": {"code", "message", "details"}}``.
"""

from __future__ import annotations

from typing import Any

CODE_STATUS: dict[str, int] = {
    "VALIDATION_ERROR": 422,
    "NOT_FOUND": 404,
    "FORBIDDEN": 403,
    "UNAUTHORIZED": 401,
    "VERSION_CONFLICT": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "NAME_CONFLICT": 409,
    "INVALID_JSON": 422,
    "CONFIRMATION_REQUIRED": 409,
    "INVALID_REFERENCE": 409,
    "MODULE_REJECTED": 422,
    "DRAFT_STATE_CONFLICT": 409,
    "AUDIT_IMMUTABLE": 403,
    "METHOD_NOT_ALLOWED": 405,
    "INTERNAL_ERROR": 500,
}


class CrmError(Exception):
    """Base class for all domain errors carrying a machine-readable code."""

    code = "INTERNAL_ERROR"
    status_code = 500
    default_message = "Внутренняя ошибка"

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Any = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.details = details if details is not None else {}
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        else:
            self.status_code = CODE_STATUS.get(self.code, self.status_code)
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class ValidationError(CrmError):
    code = "VALIDATION_ERROR"
    default_message = "Ошибка валидации"


class NotFound(CrmError):
    code = "NOT_FOUND"
    default_message = "Объект не найден"


class Forbidden(CrmError):
    code = "FORBIDDEN"
    default_message = "Доступ запрещён"


class Unauthorized(CrmError):
    code = "UNAUTHORIZED"
    default_message = "Требуется аутентификация"


class VersionConflict(CrmError):
    code = "VERSION_CONFLICT"
    default_message = "Конфликт версий схемы"


class IdempotencyConflict(CrmError):
    code = "IDEMPOTENCY_CONFLICT"
    default_message = "Ключ идемпотентности уже использован с другим payload"


class NameConflict(CrmError):
    code = "NAME_CONFLICT"
    default_message = "Имя уже занято"


class InvalidJson(CrmError):
    code = "INVALID_JSON"
    default_message = "Некорректный JSON"


class ConfirmationRequired(CrmError):
    code = "CONFIRMATION_REQUIRED"
    default_message = "Требуется подтверждение деструктивного изменения"


class InvalidReference(CrmError):
    code = "INVALID_REFERENCE"
    default_message = "Ссылка на несуществующий объект"


class ModuleRejected(CrmError):
    code = "MODULE_REJECTED"
    default_message = "Модуль поля отклонён"


class DraftStateConflict(CrmError):
    code = "DRAFT_STATE_CONFLICT"
    default_message = "Недопустимое состояние черновика"


class AuditLogImmutableError(CrmError):
    code = "AUDIT_IMMUTABLE"
    default_message = "Журнал аудита доступен только для добавления записей"


class RecordValidationError(ValidationError):
    default_message = "Запись не прошла валидацию"
