import { cleanup, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { RecordItem, Section } from '@/api'
import { SectionPage } from '@/pages/SectionPage'
import { renderWithRouter } from '@/test/render'

const SECTION: Section = {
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
    { id: 10, key: 'title', label: 'Название', type: 'text', required: true, config: {}, order: 0 },
  ],
  breadcrumbs: [
    { label: 'Главная', href: '/', collection_slug: null },
    { label: 'Сделки', href: '/c/deals', collection_slug: 'deals' },
  ],
}

const RECORD: RecordItem = {
  id: 1,
  collection: 'deals',
  data: { title: 'Сделка' },
  created_by: 'manager@example.com',
  created_at: null,
  updated_at: null,
}

const navigationState = { canWrite: true }

vi.mock('@/api/hooks', () => ({
  useNavigation: () => ({
    data: {
      menu: [],
      sections: [{ ...SECTION, can_write: navigationState.canWrite }],
      warnings: [],
    },
    isLoading: false,
  }),
  useCollection: () => ({ data: undefined, error: null, isLoading: false }),
  useRecords: () => ({
    data: { items: [RECORD], total: 1, limit: 25, offset: 0 },
    error: null,
    isLoading: false,
  }),
}))

vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({ isSuperadmin: false }),
}))

describe('SectionPage write permissions', () => {
  beforeEach(() => {
    navigationState.canWrite = true
  })

  afterEach(() => {
    cleanup()
  })

  it('hides create, edit and delete controls when can_write is false', async () => {
    navigationState.canWrite = false
    await renderWithRouter(<SectionPage slug="deals" />, '/c/deals')

    expect(await screen.findByText('Сделка')).toBeInTheDocument()
    expect(screen.getByText('только чтение')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Создать запись' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Изменить' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Удалить' })).not.toBeInTheDocument()
  })

  it('keeps the controls when can_write is true', async () => {
    await renderWithRouter(<SectionPage slug="deals" />, '/c/deals')

    expect(await screen.findByRole('button', { name: 'Создать запись' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Изменить' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Удалить' })).toBeInTheDocument()
    expect(screen.queryByText('только чтение')).not.toBeInTheDocument()
  })
})
