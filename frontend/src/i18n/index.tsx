import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import {
  getDictionary,
  getStoredLocale,
  setStoredLocale,
  type Locale,
} from './locale'
import type { UiStrings } from './ru'

interface I18nContextValue {
  locale: Locale
  setLocale: (locale: Locale) => void
  toggleLocale: () => void
  t: UiStrings
}

const I18nContext = createContext<I18nContextValue | null>(null)

function applyDocumentLocale(locale: Locale): void {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = locale
  }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => getStoredLocale())

  useEffect(() => {
    applyDocumentLocale(locale)
  }, [locale])

  const setLocale = useCallback((next: Locale) => {
    setStoredLocale(next)
    applyDocumentLocale(next)
    setLocaleState(next)
  }, [])

  const toggleLocale = useCallback(() => {
    setLocale(locale === 'ru' ? 'en' : 'ru')
  }, [locale, setLocale])

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      toggleLocale,
      t: getDictionary(locale),
    }),
    [locale, setLocale, toggleLocale],
  )

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

const fallback: I18nContextValue = {
  locale: 'ru',
  setLocale: () => undefined,
  toggleLocale: () => undefined,
  t: getDictionary('ru'),
}

function useI18nContext(): I18nContextValue {
  const context = useContext(I18nContext)
  return context ?? fallback
}

export function useI18n(): I18nContextValue {
  return useI18nContext()
}

export function useT(): UiStrings {
  return useI18nContext().t
}

export function useLocale(): Locale {
  return useI18nContext().locale
}

export type { UiStrings } from './ru'
export type { Locale } from './locale'
