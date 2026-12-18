import { getStoredLocale, intlLocale, type Locale } from './locale'

function parseDate(value: string): Date {
  const dateOnly = value.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (dateOnly) {
    return new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))
  }
  return new Date(value)
}

export function formatDateTime(value: string | null | undefined, locale: Locale = getStoredLocale()): string {
  if (!value) {
    return '—'
  }
  const date = parseDate(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function formatDate(value: string | null | undefined, locale: Locale = getStoredLocale()): string {
  if (!value) {
    return '—'
  }
  const date = parseDate(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  }).format(date)
}

export function formatNumber(value: number, locale: Locale = getStoredLocale()): string {
  return new Intl.NumberFormat(intlLocale(locale)).format(value)
}

export function formatMoney(
  minor: unknown,
  currency = 'RUB',
  locale: Locale = getStoredLocale(),
): string {
  if (typeof minor !== 'number' || !Number.isFinite(minor)) {
    return '—'
  }
  return new Intl.NumberFormat(intlLocale(locale), {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
  }).format(minor / 100)
}

export function formatMonthTitle(date: Date, locale: Locale): string {
  return new Intl.DateTimeFormat(intlLocale(locale), {
    month: 'long',
    year: 'numeric',
  }).format(date)
}

export function formatWeekday(date: Date, locale: Locale, style: 'short' | 'long' = 'short'): string {
  return new Intl.DateTimeFormat(intlLocale(locale), { weekday: style }).format(date)
}

export function formatDayNumber(date: Date, locale: Locale): string {
  return new Intl.DateTimeFormat(intlLocale(locale), { day: 'numeric' }).format(date)
}
