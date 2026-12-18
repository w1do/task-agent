import { formatDateTime as formatLocalizedDateTime } from '@/i18n/format'
import type { Locale } from '@/i18n/locale'

export function formatDateTime(value: string | null | undefined, locale?: Locale): string {
  return formatLocalizedDateTime(value, locale)
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '—'
  }
  if (typeof value === 'object') {
    return JSON.stringify(value)
  }
  return String(value)
}
