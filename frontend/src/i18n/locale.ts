import { en } from './en'
import { ru, type UiStrings } from './ru'

export type Locale = 'ru' | 'en'

export const LOCALE_STORAGE_KEY = 'crm.locale'
export const LOCALES: readonly Locale[] = ['ru', 'en']

const dictionaries: Record<Locale, UiStrings> = { ru, en }
const INTL_LOCALES: Record<Locale, string> = { ru: 'ru-RU', en: 'en-US' }

function isLocale(value: unknown): value is Locale {
  return value === 'ru' || value === 'en'
}

export function getDictionary(locale: Locale): UiStrings {
  return dictionaries[locale]
}

export function intlLocale(locale: Locale): string {
  return INTL_LOCALES[locale]
}

export function normalizeLocale(value: string | null | undefined): Locale | null {
  if (!value) {
    return null
  }
  const normalized = value.trim().toLowerCase().replace('_', '-')
  if (normalized.startsWith('en')) {
    return 'en'
  }
  if (normalized.startsWith('ru')) {
    return 'ru'
  }
  return isLocale(normalized) ? normalized : null
}

export function getStoredLocale(): Locale {
  try {
    const stored = window.localStorage.getItem(LOCALE_STORAGE_KEY)
    return normalizeLocale(stored) ?? 'ru'
  } catch {
    return 'ru'
  }
}

export function setStoredLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale)
  } catch {
    return
  }
}

export function nextLocale(locale: Locale): Locale {
  return locale === 'ru' ? 'en' : 'ru'
}

export function findMessage(locale: Locale, path: string): string | null {
  const parts = path.split('.')
  let current: unknown = dictionaries[locale]
  for (const part of parts) {
    if (!current || typeof current !== 'object' || !(part in current)) {
      return null
    }
    current = (current as Record<string, unknown>)[part]
  }
  return typeof current === 'string' ? current : null
}
