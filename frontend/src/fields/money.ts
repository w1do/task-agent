export function formatMoneyInput(minor: unknown): string {
  if (typeof minor !== 'number' || !Number.isFinite(minor)) {
    return ''
  }
  return (minor / 100).toFixed(2)
}

export function parseMoneyInput(text: string): number | null {
  const normalized = text.replace(/\s+/g, '').replace(',', '.')
  if (normalized === '') {
    return null
  }
  if (!/^-?\d+(\.\d{0,2})?$/.test(normalized)) {
    return null
  }
  const value = Number(normalized)
  if (!Number.isFinite(value)) {
    return null
  }
  return Math.round(value * 100)
}

import { formatMoney } from '@/i18n/format'
import type { Locale } from '@/i18n/locale'

export function formatMoneyValue(minor: unknown, currency = 'RUB', locale?: Locale): string {
  return formatMoney(minor, currency, locale)
}
