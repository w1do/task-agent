import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

import { createElement } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { usersApi } from '@/api'
import { ApiError, apiRequest } from '@/api/client'
import { I18nProvider, useI18n } from '@/i18n'
import { formatDate, formatMoney, formatNumber } from '@/i18n/format'
import { LOCALE_STORAGE_KEY, getStoredLocale, type Locale } from '@/i18n/locale'
import { en } from '@/i18n/en'
import { ru } from '@/i18n/ru'
import { errorMessage } from '@/lib/errors'

const srcDir = join(process.cwd(), 'src')

function flatten(value: unknown, prefix = ''): string[] {
  if (!value || typeof value !== 'object') {
    return [prefix]
  }
  return Object.entries(value as Record<string, unknown>).flatMap(([key, item]) =>
    flatten(item, prefix ? `${prefix}.${key}` : key),
  )
}

function collectSourceFiles(dir: string): string[] {
  const files: string[] = []
  for (const entry of readdirSync(dir)) {
    if (entry === 'i18n' || entry === '__tests__' || entry === 'test' || entry === 'node_modules') {
      continue
    }
    const full = join(dir, entry)
    const stats = statSync(full)
    if (stats.isDirectory()) {
      files.push(...collectSourceFiles(full))
    } else if (/\.(ts|tsx)$/.test(entry)) {
      files.push(full)
    }
  }
  return files
}

function Harness() {
  const { t, locale, setLocale } = useI18n()
  return createElement(
    'div',
    null,
    createElement('span', { 'data-testid': 'locale' }, locale),
    createElement('span', { 'data-testid': 'label' }, t.nav.sections),
    createElement('button', { type: 'button', onClick: () => setLocale('en') }, 'en'),
    createElement('button', { type: 'button', onClick: () => setLocale('ru') }, 'ru'),
  )
}

describe('i18n dictionaries', () => {
  it('has the same key tree for ru and en', () => {
    const ruKeys = flatten(ru).sort()
    const enKeys = flatten(en).sort()
    expect(enKeys).toEqual(ruKeys)
    for (const key of ruKeys) {
      const ruValue = key.split('.').reduce<unknown>(
        (value, part) => (value as Record<string, unknown>)[part],
        ru,
      )
      const enValue = key.split('.').reduce<unknown>(
        (value, part) => (value as Record<string, unknown>)[part],
        en,
      )
      expect(typeof enValue).toBe(typeof ruValue)
    }
  })

  it('keeps Cyrillic strings out of components and only inside i18n', () => {
    const offenders: string[] = []
    for (const file of collectSourceFiles(srcDir)) {
      const content = readFileSync(file, 'utf8')
      if (/[А-Яа-яЁё]/.test(content)) {
        offenders.push(file)
      }
    }
    expect(offenders).toEqual([])
  })

  it('switches locale, persists it and updates document lang', () => {
    window.localStorage.clear()
    render(createElement(I18nProvider, null, createElement(Harness)))
    expect(screen.getByTestId('label')).toHaveTextContent(ru.nav.sections)
    fireEvent.click(screen.getByRole('button', { name: 'en' }))
    expect(screen.getByTestId('label')).toHaveTextContent(en.nav.sections)
    expect(screen.getByTestId('locale')).toHaveTextContent('en')
    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe('en')
    expect(document.documentElement.lang).toBe('en')
    expect(getStoredLocale()).toBe('en')
    fireEvent.click(screen.getByRole('button', { name: 'ru' }))
    expect(screen.getByTestId('label')).toHaveTextContent(ru.nav.sections)
  })

  it('formats dates, numbers and money by locale', () => {
    expect(formatDate('2026-03-15', 'ru')).toBe('15.03.2026')
    expect(formatDate('2026-03-15', 'en')).toBe('03/15/2026')
    expect(formatNumber(1234567, 'en')).toBe('1,234,567')
    expect(formatMoney(199050, 'RUB', 'en')).toContain('1,990.50')
    expect(formatMoney(199050, 'RUB', 'ru').replace(/\u00a0|\u202f/g, ' ')).toContain('1 990,50')
  })

  it('translates API errors by code with fallback to the server message', () => {
    const forbidden = new ApiError(403, 'FORBIDDEN', 'Forbidden from server')
    expect(errorMessage(forbidden, 'ru')).toBe(ru.errors.codes.FORBIDDEN)
    expect(errorMessage(forbidden, 'en')).toBe(en.errors.codes.FORBIDDEN)
    const custom = new ApiError(422, 'CUSTOM_ERROR', 'Server text')
    expect(errorMessage(custom, 'en')).toBe('Server text')
  })

  it('sends the stored locale in Accept-Language and supports the profile locale endpoint', async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, 'en')
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await apiRequest('/api/meta')
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect((init.headers as Record<string, string>)['Accept-Language']).toBe('en')

    fetchMock.mockClear()
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ id: 7, email: 'a@b.c' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await usersApi.setLocale(7, 'en')
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/users/7/locale',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ locale: 'en' }) }),
    )
    vi.unstubAllGlobals()
  })
})

describe('i18n provider fallback', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })
  afterEach(() => {
    cleanup()
  })

  it('uses Russian when no provider is mounted', () => {
    function Bare() {
      const { t, locale } = useI18n()
      const current: Locale = locale
      return createElement('span', null, `${t.common.save}:${current}`)
    }
    render(createElement(Bare))
    expect(screen.getByText('Сохранить:ru')).toBeInTheDocument()
  })
})
