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
    "RECORD_IN_USE": 409,
    "INVALID_STAGE_TRANSITION": 409,
    "STAGE_REQUIRED_FIELDS": 422,
    "LOST_REASON_REQUIRED": 422,
    "MODULE_REJECTED": 422,
    "DRAFT_STATE_CONFLICT": 409,
    "AUDIT_IMMUTABLE": 403,
    "FORBIDDEN_SCOPE": 403,
    "TOO_MANY_ATTEMPTS": 429,
    "RATE_LIMITED": 429,
    "PAYLOAD_TOO_LARGE": 413,
    "METHOD_NOT_ALLOWED": 405,
    "INTERNAL_ERROR": 500,
    "ATTACHMENT_TYPE_NOT_ALLOWED": 422,
    "ATTACHMENT_CONTENT_MISMATCH": 422,
    "INVALID_ATTACHMENT_LINK": 403,
    "IMPORT_FAILED": 422,
    "WEBHOOK_URL_BLOCKED": 422,
    "MERGE_CONFLICT": 409,
}


def error_body(
    code: str,
    message: str,
    details: Any = None,
    trace_id: str | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else {},
            "trace_id": trace_id,
        },
    }


class CrmError(Exception):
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

    def to_payload(self, trace_id: str | None = None) -> dict[str, Any]:
        return error_body(self.code, self.message, self.details, trace_id)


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


class RecordInUse(CrmError):
    code = "RECORD_IN_USE"
    default_message = "Запись используется в связях"


class InvalidStageTransition(CrmError):
    code = "INVALID_STAGE_TRANSITION"
    default_message = "Переход сделки по стадиям запрещён"


class StageRequiredFields(CrmError):
    code = "STAGE_REQUIRED_FIELDS"
    default_message = "Не заполнены обязательные поля стадии"


class LostReasonRequired(CrmError):
    code = "LOST_REASON_REQUIRED"
    default_message = "Укажите причину проигрыша"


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


class ForbiddenScope(Forbidden):
    code = "FORBIDDEN_SCOPE"
    default_message = "Недостаточно прав ключа агента"


class TooManyAttempts(CrmError):
    code = "TOO_MANY_ATTEMPTS"
    default_message = "Слишком много неудачных попыток входа"


class AttachmentTypeNotAllowed(ValidationError):
    code = "ATTACHMENT_TYPE_NOT_ALLOWED"
    default_message = "Тип вложения не разрешён"


class AttachmentContentMismatch(ValidationError):
    code = "ATTACHMENT_CONTENT_MISMATCH"
    default_message = "Содержимое вложения не соответствует заявленному типу"


class InvalidAttachmentLink(Forbidden):
    code = "INVALID_ATTACHMENT_LINK"
    default_message = "Ссылка на скачивание вложения недействительна или истекла"


class ImportFailed(CrmError):
    code = "IMPORT_FAILED"
    default_message = "Не удалось выполнить импорт"


class WebhookUrlBlocked(ValidationError):
    code = "WEBHOOK_URL_BLOCKED"
    default_message = "Адрес вебхука запрещён правилами безопасности"


class MergeConflict(CrmError):
    code = "MERGE_CONFLICT"
    default_message = "Невозможно объединить записи"
