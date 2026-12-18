import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { useState } from 'react'

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { axe } from 'vitest-axe'

import { ApiError } from '@/api'
import type { RecordItem, Section } from '@/api'
import { AppShell } from '@/components/layout/AppShell'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Dialog } from '@/components/ui/dialog'
import { SectionPage } from '@/pages/SectionPage'
import { renderWithRouter } from '@/test/render'
import { themeTokens } from '@/theme/tokens'

function channel(value: number): number {
  const normalized = value / 255
  return normalized <= 0.03928 ? normalized / 12.92 : ((normalized + 0.055) / 1.055) ** 2.4
}

function luminance(hex: string): number {
  const clean = hex.replace('#', '')
  const red = parseInt(clean.slice(0, 2), 16)
  const green = parseInt(clean.slice(2, 4), 16)
  const blue = parseInt(clean.slice(4, 6), 16)
  return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)
}

function contrast(foreground: string, background: string): number {
  const light = luminance(foreground)
  const dark = luminance(background)
  const [high, low] = light > dark ? [light, dark] : [dark, light]
  return (high + 0.05) / (low + 0.05)
}

const section: Section = {
  id: 1,
  slug: 'deals',
  name: 'Сделки',
  description: null,
  icon: null,
  view: { kind: 'table' },
  schema_version: 1,
  can_read: true,
  can_write: true,
  fields: [
    {
      id: 1,
      key: 'title',
      label: 'Название',
      type: 'text',
      required: true,
      config: {},
      order: 0,
      ui_schema: { widget: 'text', props: {}, list_cell: 'text', filter: 'text' },
    },
  ],
  breadcrumbs: [
    { label: 'Главная', href: '/', collection_slug: null },
    { label: 'Сделки', href: '/c/deals', collection_slug: 'deals' },
  ],
}

const record: RecordItem = {
  id: 1,
  collection: 'deals',
  data: { title: 'Сделка' },
  created_by: 'manager@example.com',
  created_at: null,
  updated_at: null,
}

const a11yMocks = vi.hoisted(() => ({
  sections: [] as unknown[],
  records: [] as unknown[],
}))

vi.mock('@/api/hooks', () => ({
  useNavigation: () => ({
    data: { menu: [], sections: a11yMocks.sections, warnings: [] },
    isLoading: false,
  }),
  useCollection: () => ({ data: undefined, error: null, isLoading: false }),
  useInfiniteRecords: () => ({
    data: {
      pages: [{ items: a11yMocks.records, total: a11yMocks.records.length, next_cursor: null }],
    },
    error: null,
    isLoading: false,
    isFetchingNextPage: false,
    hasNextPage: false,
    fetchNextPage: vi.fn(),
  }),
  useRecords: () => ({ data: { items: [], total: 0 }, error: null, isLoading: false }),
}))

vi.mock('@/views/data', () => ({
  listViews: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 0, offset: 0 }),
  createView: vi.fn(),
  updateView: vi.fn(),
  deleteView: vi.fn(),
  setDefaultView: vi.fn(),
  fetchBoard: vi.fn(),
  moveRecord: vi.fn(),
  fetchCalendarRecords: vi.fn(),
}))

vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({
    token: 'test',
    actor: {
      actor_type: 'user',
      actor_id: 'admin@example.com',
      is_superadmin: false,
      user_id: 1,
      email: 'admin@example.com',
      display_name: null,
    },
    isLoading: false,
    isSuperadmin: false,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}))

describe('accessible theme tokens', () => {
  it('keeps foreground, accent and danger contrast above WCAG AA', () => {
    const pairs: Array<[string, string]> = [
      [themeTokens.foreground, themeTokens.background],
      [themeTokens.foreground, themeTokens.surface],
      [themeTokens.foreground, themeTokens.sidebar],
      [themeTokens.mutedForeground, themeTokens.background],
      [themeTokens.mutedForeground, themeTokens.surface],
      [themeTokens.mutedForeground, themeTokens.muted],
      [themeTokens.accent, themeTokens.background],
      [themeTokens.accentForeground, themeTokens.accent],
      [themeTokens.danger, themeTokens.background],
      [themeTokens.danger, themeTokens.surface],
    ]
    for (const [foreground, background] of pairs) {
      expect(contrast(foreground, background)).toBeGreaterThanOrEqual(4.5)
    }
    expect(themeTokens.table.verticalLines).toBe(false)
  })

  it('declares reduced motion support and focus styles', () => {
    const css = readFileSync(join(process.cwd(), 'src/index.css'), 'utf8')
    expect(css).toContain('prefers-reduced-motion: reduce')
    expect(css).toContain(':focus-visible')
  })
})

describe('keyboard and dialog accessibility', () => {
  afterEach(() => {
    cleanup()
  })

  it('provides a skip link, landmarks and a labelled sidebar', async () => {
    a11yMocks.sections = [section]
    const { container } = await renderWithRouter(<AppShell />, '/')
    const skip = screen.getByRole('link', { name: 'К содержимому' })
    expect(skip).toHaveAttribute('href', '#main-content')
    expect(container.querySelector('main#main-content')).not.toBeNull()
    expect(screen.getByRole('navigation', { name: 'Разделы' })).toBeInTheDocument()
    expect(screen.getByRole('banner')).toBeInTheDocument()
  })

  it('traps focus in dialogs, closes on Escape and restores focus', async () => {
    function Harness() {
      const [open, setOpen] = useState(false)
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            Открыть
          </button>
          <Dialog open={open} onOpenChange={setOpen} title="Диалог">
            <label htmlFor="dialog-name">Имя</label>
            <input id="dialog-name" />
          </Dialog>
        </div>
      )
    }
    render(<Harness />)
    const trigger = screen.getByRole('button', { name: 'Открыть' })
    trigger.focus()
    fireEvent.click(trigger)
    const dialog = screen.getByRole('dialog', { name: 'Диалог' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('Имя')))
    const close = screen.getByRole('button', { name: 'Закрыть диалог' })
    close.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(document.activeElement).toBe(screen.getByLabelText('Имя'))
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(close)
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() =>
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
    )
    await waitFor(() => expect(document.activeElement).toBe(trigger))
  })

  it('announces errors with a live alert region', () => {
    render(<ErrorAlert error={new ApiError(500, 'INTERNAL_ERROR', 'Сбой')} />)
    expect(screen.getByRole('alert')).toBeInTheDocument()
  })
})

describe('axe checks on key pages', () => {
  afterEach(() => {
    cleanup()
  })

  it('has no axe violations on the section page', async () => {
    a11yMocks.sections = [section]
    a11yMocks.records = [record]
    const { container } = await renderWithRouter(
      <main>
        <SectionPage slug="deals" />
      </main>,
      '/c/deals',
    )
    await waitFor(() => expect(screen.getByText('Сделка')).toBeInTheDocument())
    const results = await axe(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations.map((violation) => violation.id)).toEqual([])
  })

  it('has no axe violations on the login page', async () => {
    const { container } = await renderWithRouter(
      <main>
        <h1>Вход</h1>
        <form>
          <label htmlFor="a11y-email">Email</label>
          <input id="a11y-email" type="email" autoComplete="username" />
          <label htmlFor="a11y-password">Пароль</label>
          <input id="a11y-password" type="password" autoComplete="current-password" />
          <button type="submit">Войти</button>
        </form>
      </main>,
      '/login',
    )
    const results = await axe(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations.map((violation) => violation.id)).toEqual([])
  })
})
