import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { BoardResponse, Field, RecordItem } from '@/api'
import { SectionPage } from '@/pages/SectionPage'
import { renderWithRouter } from '@/test/render'
import { CalendarView } from '@/views/CalendarView'
import { CardsView } from '@/views/CardsView'
import { KanbanView } from '@/views/KanbanView'
import { ViewSwitcher } from '@/views/ViewSwitcher'
import type { ViewState } from '@/views/viewConfig'

const fields: Field[] = [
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
  {
    id: 2,
    key: 'status',
    label: 'Статус',
    type: 'status',
    required: false,
    config: {
      options: [
        { value: 'new', label: 'Новый', color: 'blue' },
        { value: 'done', label: 'Готово', color: 'green' },
      ],
    },
    order: 1,
    ui_schema: {
      widget: 'select',
      props: {
        options: [
          { value: 'new', label: 'Новый', color: 'blue' },
          { value: 'done', label: 'Готово', color: 'green' },
        ],
      },
      list_cell: 'status',
      filter: 'select',
    },
  },
  {
    id: 3,
    key: 'due',
    label: 'Срок',
    type: 'date',
    required: false,
    config: {},
    order: 2,
    ui_schema: { widget: 'date', props: {}, list_cell: 'text', filter: 'date' },
  },
]

const STATE: ViewState = {
  viewId: null,
  kind: 'table',
  filters: [],
  sort: '',
  columns: [],
  groupBy: 'status',
  dateField: 'due',
  cardFields: ['title', 'status'],
  q: '',
  mode: 'month',
}

function record(id: number, data: Record<string, unknown>): RecordItem {
  return {
    id,
    collection: 'deals',
    data,
    created_by: 'manager@example.com',
    created_at: null,
    updated_at: null,
  }
}

const mocks = vi.hoisted(() => ({
  listViews: vi.fn(),
  fetchBoard: vi.fn(),
  moveRecord: vi.fn(),
  fetchCalendarRecords: vi.fn(),
  section: null as unknown,
  records: [] as unknown[],
}))

vi.mock('@/views/data', () => ({
  listViews: mocks.listViews,
  createView: vi.fn(),
  updateView: vi.fn(),
  deleteView: vi.fn(),
  setDefaultView: vi.fn(),
  fetchBoard: mocks.fetchBoard,
  moveRecord: mocks.moveRecord,
  fetchCalendarRecords: mocks.fetchCalendarRecords,
}))

vi.mock('@/api/hooks', () => ({
  useNavigation: () => ({
    data: { menu: [], sections: mocks.section ? [mocks.section] : [], warnings: [] },
    isLoading: false,
  }),
  useCollection: () => ({ data: undefined, error: null, isLoading: false }),
  useInfiniteRecords: () => ({
    data: {
      pages: [{ items: mocks.records, total: mocks.records.length, next_cursor: null }],
    },
    error: null,
    isLoading: false,
    isFetchingNextPage: false,
    hasNextPage: false,
    fetchNextPage: vi.fn(),
  }),
}))

vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({ isSuperadmin: false }),
}))

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

describe('view switching and kanban', () => {
  beforeEach(() => {
    mocks.listViews.mockResolvedValue({ items: [], total: 0, limit: 0, offset: 0 })
    mocks.fetchBoard.mockReset()
    mocks.moveRecord.mockReset()
    mocks.section = null
    mocks.records = []
  })

  afterEach(() => {
    cleanup()
  })

  it('switches view kinds from the switcher', () => {
    const onChange = vi.fn()
    render(<ViewSwitcher kind="table" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: 'Канбан' }))
    expect(onChange).toHaveBeenCalledWith('kanban')
    fireEvent.click(screen.getByRole('button', { name: 'Календарь' }))
    expect(onChange).toHaveBeenCalledWith('calendar')
    fireEvent.click(screen.getByRole('button', { name: 'Карточки' }))
    expect(onChange).toHaveBeenCalledWith('cards')
  })

  it('renders board columns, loads more by cursor and moves cards with keyboard and drag', async () => {
    const first: BoardResponse = {
      collection: 'deals',
      group_by: 'status',
      field: { key: 'status', label: 'Статус', type: 'status', config: {} },
      columns: [
        {
          value: 'new',
          label: 'Новый',
          color: 'blue',
          count: 2,
          items: [record(1, { title: 'Сделка 1', status: 'new' })],
          next_cursor: 'cursor-1',
        },
        {
          value: 'done',
          label: 'Готово',
          color: 'green',
          count: 0,
          items: [],
          next_cursor: null,
        },
      ],
      total: 2,
      limit: 25,
    }
    mocks.fetchBoard.mockResolvedValue(first)
    mocks.fetchBoard.mockResolvedValueOnce(first).mockResolvedValueOnce({
      ...first,
      columns: [
        {
          value: 'new',
          label: 'Новый',
          color: 'blue',
          count: 2,
          items: [record(2, { title: 'Сделка 2', status: 'new' })],
          next_cursor: null,
        },
      ],
    })
    mocks.moveRecord.mockResolvedValue(record(1, { title: 'Сделка 1', status: 'done' }))
    const onEdit = vi.fn()

    wrap(
      <KanbanView
        slug="deals"
        fields={fields}
        state={{ ...STATE, kind: 'kanban' }}
        canWrite
        onEdit={onEdit}
      />,
    )

    expect(await screen.findByRole('heading', { name: 'Новый' })).toBeInTheDocument()
    expect(screen.getByText('Сделка 1')).toBeInTheDocument()
    expect(screen.getByText('2')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Ещё' }))
    await waitFor(() =>
      expect(mocks.fetchBoard).toHaveBeenLastCalledWith(
        'deals',
        expect.objectContaining({ column: 'new', cursor: 'cursor-1' }),
      ),
    )
    expect(await screen.findByText('Сделка 2')).toBeInTheDocument()

    const card = screen.getByText('Сделка 1').closest('article')
    expect(card).not.toBeNull()
    fireEvent.keyDown(card as HTMLElement, { key: 'ArrowRight' })
    await waitFor(() =>
      expect(mocks.moveRecord).toHaveBeenCalledWith('deals', 1, { status: 'done' }),
    )

    mocks.moveRecord.mockClear()
    const transfer = {
      data: {} as Record<string, string>,
      setData(key: string, value: string) {
        this.data[key] = value
      },
      getData(key: string) {
        return this.data[key] ?? ''
      },
    }
    fireEvent.dragStart(card as HTMLElement, { dataTransfer: transfer })
    fireEvent.dragOver(screen.getByRole('region', { name: 'Готово' }), { dataTransfer: transfer })
    fireEvent.drop(screen.getByRole('region', { name: 'Готово' }), { dataTransfer: transfer })
    await waitFor(() =>
      expect(mocks.moveRecord).toHaveBeenCalledWith('deals', 1, { status: 'done' }),
    )
  })

  it('switches the section page to kanban from the view switcher', async () => {
    mocks.section = {
      id: 1,
      slug: 'deals',
      name: 'Сделки',
      description: null,
      icon: null,
      view: { kind: 'table' },
      schema_version: 1,
      can_read: true,
      can_write: true,
      fields,
      breadcrumbs: [],
    }
    mocks.records = [record(1, { title: 'Сделка 1', status: 'new' })]
    mocks.fetchBoard.mockResolvedValue({
      collection: 'deals',
      group_by: 'status',
      field: { key: 'status', label: 'Статус', type: 'status', config: {} },
      columns: [
        {
          value: 'new',
          label: 'Новый',
          color: 'blue',
          count: 1,
          items: [record(1, { title: 'Сделка 1', status: 'new' })],
          next_cursor: null,
        },
      ],
      total: 1,
      limit: 25,
    })
    await renderWithRouter(<SectionPage slug="deals" />, '/c/deals')
    fireEvent.click(screen.getByRole('button', { name: 'Канбан' }))
    expect(await screen.findByRole('heading', { name: 'Новый' })).toBeInTheDocument()
    expect(mocks.fetchBoard).toHaveBeenCalledWith(
      'deals',
      expect.objectContaining({ group_by: 'status' }),
    )
  })
})

describe('calendar and cards views', () => {
  beforeEach(() => {
    mocks.fetchCalendarRecords.mockReset()
  })

  afterEach(() => {
    cleanup()
  })

  it('groups records by day, navigates periods and opens the editor on click', async () => {
    const now = new Date()
    const month = String(now.getMonth() + 1).padStart(2, '0')
    const day = `${now.getFullYear()}-${month}-15`
    mocks.fetchCalendarRecords.mockResolvedValue({
      items: [record(3, { title: 'Встреча', due: day })],
      total: 1,
      limit: 200,
      offset: 0,
    })
    const onEdit = vi.fn()
    const onModeChange = vi.fn()

    wrap(
      <CalendarView
        slug="deals"
        fields={fields}
        state={{ ...STATE, kind: 'calendar' }}
        canWrite
        onModeChange={onModeChange}
        onEdit={onEdit}
      />,
    )

    const meeting = await screen.findByRole('button', { name: 'Встреча' })
    expect(screen.getByRole('grid', { name: 'Календарь' })).toBeInTheDocument()
    expect(mocks.fetchCalendarRecords).toHaveBeenCalledWith(
      'deals',
      'due',
      expect.any(String),
      expect.any(String),
    )
    fireEvent.click(meeting)
    expect(onEdit).toHaveBeenCalledWith(expect.objectContaining({ id: 3 }))

    fireEvent.click(screen.getByRole('button', { name: 'Следующий период' }))
    await waitFor(() => expect(mocks.fetchCalendarRecords.mock.calls.length).toBeGreaterThan(1))
    fireEvent.click(screen.getByRole('button', { name: 'Неделя' }))
    expect(onModeChange).toHaveBeenCalledWith('week')
  })

  it('renders cards with selected fields and opens the editor', () => {
    const onEdit = vi.fn()
    wrap(
      <CardsView
        fields={fields}
        records={[record(1, { title: 'Сделка 1', status: 'new' })]}
        cardFields={['title', 'status']}
        isLoading={false}
        onEdit={onEdit}
      />,
    )
    expect(screen.getByText('Сделка 1')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Открыть запись/ }))
    expect(onEdit).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }))
  })
})
