import { ApiError } from '@/api/client'

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  if (error instanceof Error) {
    return error.message
  }
  return 'Неизвестная ошибка'
}

const CODE_HINTS: Record<string, string> = {
  VERSION_CONFLICT:
    'Схема коллекции изменилась, пока черновик редактировался. Превью перезагружено, проверьте изменения и повторите.',
  CONFIRMATION_REQUIRED:
    'Черновик содержит деструктивные изменения. Подтвердите применение, чтобы потерять данные осознанно.',
  NAME_CONFLICT:
    'Имя коллекции или поля уже занято. Исправьте операции черновика и сохраните его.',
  FORBIDDEN: 'У вашей учётной записи нет прав на это действие.',
  UNAUTHORIZED: 'Сессия истекла. Войдите в систему заново.',
  INVALID_JSON: 'Проверьте синтаксис JSON в редакторе операций.',
  INVALID_REFERENCE: 'Операция ссылается на несуществующую коллекцию или поле.',
  DRAFT_STATE_CONFLICT: 'Черновик уже применён или отклонён и не может быть изменён.',
  MODULE_REJECTED: 'Модуль поля отклонён при регистрации.',
  NOT_FOUND: 'Объект не найден — возможно, он был удалён.',
}

export function errorHint(error: unknown): string | null {
  if (error instanceof ApiError) {
    return CODE_HINTS[error.code] ?? null
  }
  return null
}

export function apiErrorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null
}
