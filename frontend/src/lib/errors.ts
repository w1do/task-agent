import { ApiError } from '@/api/client'
import { getDictionary, getStoredLocale, type Locale } from '@/i18n/locale'

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function errorMessage(error: unknown, locale: Locale = getStoredLocale()): string {
  const dictionary = getDictionary(locale)
  if (error instanceof ApiError) {
    const translated = dictionary.errors.codes[error.code]
    return translated ?? error.message
  }
  if (error instanceof Error) {
    return error.message
  }
  return dictionary.errors.unknown
}

export function errorHint(error: unknown, locale: Locale = getStoredLocale()): string | null {
  if (error instanceof ApiError) {
    return getDictionary(locale).errors.hints[error.code] ?? null
  }
  return null
}

export function apiErrorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null
}
